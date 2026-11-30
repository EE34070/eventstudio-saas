"""Console plateforme : rôle éditeur, modules et options par société, logiciels métier, accès support, démos, verrouillage.

Sans Clerk ni MongoDB réels ; données fictives.
"""
import plans
import platform_core as pc
from conftest import ORG_A, ORG_B

P = "/api/platform"


async def grant(platform, uid="alice"):
    await platform.control.users.update_one({"user_id": uid}, {"$set": {"platform_role": "admin"}})


async def test_console_reserved_to_editor(client, as_user, platform):
    for path in ("/orgs", "/products", "/catalog", "/journal", "/support/orgs"):
        assert (await client.get(P + path, headers=as_user("bob"))).status_code == 403
    assert (await client.post(P + "/support/enter", headers=as_user("bob"), json={"org_id": ORG_A})).status_code == 403


async def test_historical_org_unchanged(client, as_user, platform):
    """Société sans logiciel métier ni surcharge : rubriques identiques au calcul de l'offre, toutes les options disponibles selon ses rubriques."""
    me = (await client.get("/api/me", headers=as_user("bob"))).json()
    org = await platform.control.orgs.find_one({"id": ORG_B}, {"_id": 0})
    base = set(plans.plan_of(org)["sections"]) | set(plans.subscription(org).get("addons") or [])
    assert set(me["plan"]["sections"]) == base
    assert me["product"] is None and me["platform"] == {"admin": False, "support": False, "home_org_id": ORG_B}
    assert me["features"]["quote.dj"] is True  # module dj coché
    assert all(me["features"][k] for k, f in pc.FEATURES.items() if not f["requires"] or f["requires"].split(":")[1] in base | {"dj"})


async def test_product_applied_hides_sections_and_options(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    prev = (await client.post(f"{P}/orgs/{ORG_B}/product", headers=A, json={"product_key": "wedding"})).json()["preview"]
    assert "Stock & entrepôts" in prev["sections_off"] and "wedding_planner" in prev["modules_on"] and "dj" in prev["modules_off"]
    assert any("Logistique" in x for x in prev["features_off"])
    # L'aperçu ne change rien
    assert (await client.get("/api/me", headers=as_user("bob"))).json()["product"] is None
    r = await client.post(f"{P}/orgs/{ORG_B}/product", headers=A, json={"product_key": "wedding", "confirm": True})
    assert r.json()["saved"]
    me = (await client.get("/api/me", headers=as_user("bob"))).json()
    assert me["product"]["name"] == "EventStudio Wedding" and me["org"]["modules"] == ["wedding_planner"]
    assert "stock" not in me["plan"]["sections"] and "events" in me["plan"]["sections"]
    assert me["features"]["quote.logistics"] is False and me["features"]["quote.numbering"] is True
    assert (await client.get("/api/warehouses", headers=as_user("bob"))).status_code == 403
    assert (await client.get("/api/events", headers=as_user("bob"))).status_code == 200
    # Fiche société : origines
    d = (await client.get(f"{P}/orgs/{ORG_B}", headers=A)).json()
    assert {s["key"]: s["origin"] for s in d["sections"]}["stock"] == "removed"
    assert {f["key"]: f["origin"] for f in d["features"]}["quote.logistics"] in ("removed", "dependency_off")
    assert d["journal"] and d["journal"][0]["action"] == "org_config"


async def test_manual_config_and_reactivation_keeps_data(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    c = await client.post("/api/contacts", headers=as_user("bob"), json={"first_name": "Gardé", "last_name": "Après", "kind": "particulier"})
    assert c.status_code in (200, 201), c.text
    body = {"modules": ["dj"], "sections_removed": ["contacts"], "features_removed": ["quote.numbering"]}
    prev = (await client.put(f"{P}/orgs/{ORG_B}/config", headers=A, json=body)).json()["preview"]
    assert prev["sections_off"] == ["Contacts"]
    await client.put(f"{P}/orgs/{ORG_B}/config", headers=A, json={**body, "confirm": True})
    assert (await client.get("/api/contacts", headers=as_user("bob"))).status_code == 403
    assert (await client.get("/api/me", headers=as_user("bob"))).json()["features"]["quote.numbering"] is False
    await client.put(f"{P}/orgs/{ORG_B}/config", headers=A, json={"modules": ["dj"], "confirm": True})
    assert any(x.get("last_name") == "Après" for x in (await client.get("/api/contacts", headers=as_user("bob"))).json())
    bad = await client.put(f"{P}/orgs/{ORG_B}/config", headers=A, json={"modules": ["inconnu"], "confirm": True})
    assert bad.status_code == 400


async def test_locked_org_is_read_only(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    assert (await client.post(f"{P}/orgs/{ORG_B}/lock", headers=A, json={"locked": True})).status_code == 200
    assert (await client.put(f"{P}/orgs/{ORG_B}/config", headers=A, json={"modules": [], "confirm": True})).status_code == 409
    assert (await client.post(f"{P}/orgs/{ORG_B}/product", headers=A, json={"product_key": "wedding", "confirm": True})).status_code == 409
    assert (await client.get(f"{P}/orgs/{ORG_B}", headers=A)).json()["locked"] is True
    assert (await client.get("/api/me", headers=as_user("bob"))).json()["org"]["modules"] == ["dj"]


async def test_support_access_switches_org_and_is_logged(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    await client.post("/api/contacts", headers=as_user("bob"), json={"first_name": "Client", "last_name": "De B", "kind": "particulier"})
    assert (await client.post(f"{P}/support/enter", headers=A, json={"org_id": ORG_B})).status_code == 200
    me = (await client.get("/api/me", headers=A)).json()
    assert me["org"]["id"] == ORG_B and me["platform"]["support"] is True and me["platform"]["home_org_id"] == ORG_A
    names = [c.get("last_name") for c in (await client.get("/api/contacts", headers=A)).json()]
    assert "De B" in names
    logs = (await client.get("/api/audit-logs", headers=as_user("bob"))).json()
    rows = logs["rows"]
    assert any(l.get("action") == "platform_support_access" for l in rows)
    # La fiche de l'éditeur dans sa propre société n'est pas modifiée
    u = await platform.control.users.find_one({"user_id": "alice"}, {"_id": 0})
    assert u["org_id"] == ORG_A and u["role"] == "admin"
    await client.post(f"{P}/support/exit", headers=A)
    assert (await client.get("/api/me", headers=A)).json()["org"]["id"] == ORG_A


async def test_suspended_org_blocked_except_support(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    await client.post(f"{P}/orgs/{ORG_B}/status", headers=A, json={"status": "suspended"})
    assert (await client.get("/api/events", headers=as_user("bob"))).status_code == 403
    await client.post(f"{P}/support/enter", headers=A, json={"org_id": ORG_B})
    assert (await client.get("/api/events", headers=A)).status_code == 200
    await client.post(f"{P}/orgs/{ORG_B}/status", headers=A, json={"status": "active"})
    assert (await client.get("/api/events", headers=as_user("bob"))).status_code == 200


async def test_demo_and_product_reapply(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    r = await client.post(f"{P}/demos", headers=A, json={"product_key": "restaurant"})
    assert r.status_code == 201, r.text
    demo = r.json()["id"]
    me = (await client.get("/api/me", headers=A)).json()
    assert me["org"]["id"] == demo and me["platform"]["demo"] and me["org"]["modules"] == ["restaurant"]
    assert (await client.get("/api/restaurant/dashboard", headers=A)).status_code == 200
    assert (await client.get("/api/warehouses", headers=A)).status_code == 403
    orgs = (await client.get(f"{P}/orgs", headers=A)).json()
    assert any(o["id"] == demo and o["is_demo"] and o["product"] == "EventStudio Restaurant" for o in orgs)
    # Modifier le logiciel ne change pas la société tant qu'il n'est pas réappliqué
    p = next(x for x in (await client.get(f"{P}/products", headers=A)).json() if x["key"] == "restaurant")
    p2 = {**p, "sections": p["sections"] + ["communication"]}
    assert (await client.put(f"{P}/products/restaurant", headers=A, json=p2)).status_code == 200
    assert "communication" not in (await client.get("/api/me", headers=A)).json()["plan"]["sections"]
    diffs = (await client.get(f"{P}/products/restaurant/apply", headers=A)).json()
    d = next(x for x in diffs if x["org_id"] == demo)
    assert d["diff"]["sections_on"] == [pc.SECTION_LABELS["communication"]]
    await client.post(f"{P}/products/restaurant/apply", headers=A, json={"org_ids": [demo]})
    assert "communication" in (await client.get("/api/me", headers=A)).json()["plan"]["sections"]
    assert (await client.delete(f"{P}/products/restaurant", headers=A)).status_code == 409
    j = (await client.get(f"{P}/journal", headers=A)).json()
    assert {"demo_create", "support_enter", "product_update", "org_config"} <= {x["action"] for x in j}


async def test_products_validation(client, as_user, platform):
    await grant(platform)
    A = as_user("alice")
    bad = {"key": "test", "name": "Test", "sections": ["inconnue"], "modules": [], "removed_features": []}
    assert (await client.post(f"{P}/products", headers=A, json=bad)).status_code == 400
    ok = {"key": "traiteur", "name": "EventStudio Traiteur", "sections": ["events", "quotes", "contacts"], "modules": ["restaurant"], "removed_features": ["quote.logistics"]}
    assert (await client.post(f"{P}/products", headers=A, json=ok)).status_code == 201
    assert (await client.post(f"{P}/products", headers=A, json=ok)).status_code == 409
