"""Module Restaurant : moteur de calcul, espaces, carte, événements, devis, formulaire public, préparation,
pré-commande, annulation, relances, cloisonnement entre sociétés.

Données fictives, sans Clerk, Stripe, Gmail ni IA réels.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

import restaurant_core as rc
import restaurant_svc as svc
from conftest import ORG_A, ORG_B

API = "/api/restaurant"
PUB = "/api/public/restaurant"


def day(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def next_saturday(min_days: int = 40) -> str:
    d = date.today() + timedelta(days=min_days)
    while d.weekday() != 5:
        d += timedelta(days=1)
    return d.isoformat()


# ---------------------------------------------------------------------------------------------
# Moteur de calcul (fonctions pures)
# ---------------------------------------------------------------------------------------------
def test_taxes_france_and_quebec():
    fr = rc.tax_profile("FR")
    qc = rc.tax_profile("CA-QC")
    lines = [{"ht": 100.0, "tax_category": "food"}, {"ht": 50.0, "tax_category": "alcohol"}]
    t = rc.tax_breakdown(lines, fr)
    assert [(x["label"], x["amount"]) for x in t] == [("TVA 10 %", 10.0), ("TVA 20 %", 10.0)]
    q = rc.tax_breakdown(lines, qc)
    assert {x["label"]: x["amount"] for x in q} == {"TPS 5 %": 7.5, "TVQ 9.975 %": 14.96}
    assert rc.rate_of(qc, "food") == 14.975
    over = rc.tax_profile("FR", {"FR": {"room_hire": {"tva": 10}}})
    assert rc.rate_of(over, "room_hire") == 10


def test_event_lines_min_spend_fees_service_charge():
    fr = rc.tax_profile("FR")
    space = {"id": "s1", "name": {"fr": "Véranda"}, "establishment_id": "e", "capacities": {"seated": 40},
             "pricing": {"hire_mode": "flat", "hire_price": 200},
             "slot_rules": [{"slot": "soir", "weekdays": [5], "min_spend_mode": "amount", "min_spend": 1500}]}
    menu = {"id": "m1", "name": {"fr": "Découverte"}, "price": 40, "tax_category": "food"}
    fees = [{"id": "f1", "kind": "corkage", "unit": "bottle", "amount": 15, "tax_category": "fee", "auto": True},
            {"id": "f2", "kind": "cake", "unit": "person", "amount": 2, "tax_category": "fee", "auto": True}]
    sat = next_saturday()
    block = {"space_ids": ["s1"], "date": sat, "slot": "soir", "covers": 30, "menus": [{"menu_id": "m1"}], "corkage_bottles": 6, "cake_brought": True}
    w = {"spaces": [space], "menus": {"m1": menu}, "extras": {}, "packages": {}, "fees": fees, "service_charge": {"mode": "percent", "value": 10, "taxable": False}}
    c = rc.event_lines(block, w, fr)
    labels = {l["label"]: l for l in c["lines"]}
    assert labels["Privatisation — Véranda"]["ht"] == 200
    assert labels["Menu Découverte"]["ht"] == 1200
    assert labels["Droit de bouchon"]["qty"] == 6 and labels["Droit de gâteau"]["qty"] == 30
    assert c["min_spend_complement"] == 300.0  # 1500 - 1200 de restauration
    assert c["service_charge_untaxed"] == round((200 + 1200 + 90 + 60 + 300) * 0.10, 2)
    # Un mardi : pas de minimum de dépense
    tue = (datetime.strptime(sat, "%Y-%m-%d") + timedelta(days=3)).strftime("%Y-%m-%d")
    assert rc.event_lines({**block, "date": tue}, w, fr)["min_spend_complement"] == 0


def test_package_split_study_day():
    fr = rc.tax_profile("FR")
    pkg = {"id": "p", "name": {"fr": "Journée d'étude"}, "price": 69, "pricing": "per_person", "includes_space": True,
           "tax_split": [{"category": "food", "pct": 70}, {"category": "room_hire", "pct": 30}]}
    c = rc.event_lines({"space_ids": [], "covers": 20, "package_id": "p"}, {"packages": {"p": pkg}, "spaces": []}, fr)
    assert [round(l["ht"], 2) for l in c["lines"]] == [966.0, 414.0]
    assert c["total_ht"] == 1380.0 and c["total_tax"] == round(96.6 + 82.8, 2)


def test_cancellation_tiers():
    ev = (datetime.now(timezone.utc) + timedelta(days=60)).strftime("%Y-%m-%d")
    pol = rc.DEFAULT_CANCELLATION
    far = rc.cancellation(pol, ev, 600, 2000)
    assert far["refund"] == 600 and far["retained"] == 0
    mid = rc.cancellation(pol, ev, 600, 2000, when=datetime.now(timezone.utc) + timedelta(days=40))
    assert mid["retained"] == 300 and mid["refund"] == 300
    late = rc.cancellation(pol, ev, 600, 2000, when=datetime.now(timezone.utc) + timedelta(days=59, hours=12))
    assert late["late"] and late["retained"] == 600 and late["extra_due"] == 1400


def test_recipe_cost_subrecipe_yield_and_production():
    ings = {"i1": {"id": "i1", "name": "Bœuf", "unit": "kg", "purchase_price": 30, "yield_pct": 80, "allergens": []},
            "i2": {"id": "i2", "name": "Beurre", "unit": "kg", "purchase_price": 10, "allergens": ["lait"], "supplier": "Crèmerie"}}
    sauce = {"id": "r2", "name": "Sauce", "portions": 10, "lines": [{"ingredient_id": "i2", "qty": 500, "unit": "g"}]}
    plat = {"id": "r1", "name": "Bœuf sauce", "portions": 4, "lines": [{"ingredient_id": "i1", "qty": 800, "unit": "g"}, {"sub_recipe_id": "r2", "qty": 4}]}
    c = rc.recipe_cost(plat, ings, {"r1": plat, "r2": sauce})
    assert c["total"] == round(0.8 / 0.8 * 30 + 4 * 0.5, 2) and c["per_portion"] == 8.0 and c["allergens"] == ["lait"]
    assert rc.ratio(8, 25) == 32.0
    dishes = {"d1": {"id": "d1", "name": {"fr": "Bœuf"}, "recipe_id": "r1"}}
    p = rc.production({"d1": 8}, dishes, {"r1": plat, "r2": sauce}, ings)
    q = {i["name"]: i["qty"] for g in p["groups"] for i in g["items"]}
    assert q["Bœuf"] == 2.0 and q["Beurre"] == 0.4


def test_conflicts_combined_and_whole_venue():
    sp = [{"id": "a", "establishment_id": "e", "kind": "room"}, {"id": "b", "establishment_id": "e", "kind": "room"}, {"id": "all", "establishment_id": "e", "kind": "whole_venue"}]
    bk = [{"space_ids": ["a", "b"], "date": "2030-01-05", "start": "19:00", "end": "23:30", "status": "option"}]
    assert rc.conflicts({"space_ids": ["b"], "date": "2030-01-05", "start": "20:00", "end": "22:00"}, bk, sp)
    assert not rc.conflicts({"space_ids": ["b"], "date": "2030-01-05", "start": "12:00", "end": "15:00"}, bk, sp)
    assert rc.conflicts({"space_ids": ["all"], "date": "2030-01-05", "start": "20:00", "end": "22:00"}, bk, sp)


def test_staff_needs_and_allergy_alerts():
    n = {x["role"]: x["count"] for x in rc.staff_needs(30, "seated")}
    assert n["serveur"] == 2 and n["chef"] == 1 and n["barman"] == 1
    dishes = {"x": {"id": "x", "name": {"fr": "Tarte noix"}, "category": "dessert", "allergens": ["fruits_a_coque", "gluten"]},
              "y": {"id": "y", "name": {"fr": "Sorbet"}, "category": "dessert", "allergens": []}}
    menus = {"m": {"id": "m", "courses": [{"name": {"fr": "Dessert"}, "dish_ids": ["x", "y"]}]}}
    al = rc.allergy_alerts({"menus": [{"menu_id": "m"}], "allergies": [{"label": "Allergie aux noix", "count": 1}]}, menus, dishes)
    assert al and al[0]["dish"] == "Tarte noix" and al[0]["alternatives"] == ["Sorbet"]


# ---------------------------------------------------------------------------------------------
# Parcours API
# ---------------------------------------------------------------------------------------------
@pytest.fixture
async def setup(platform, monkeypatch):
    await platform.control.orgs.update_one({"id": ORG_A}, {"$set": {"modules": ["restaurant"]}})
    sent = []

    async def fake_mail(org, to, subject, text):
        sent.append({"to": to, "subject": subject, "text": text})
        return True
    monkeypatch.setattr(svc, "mail", fake_mail)
    return sent


async def seed(client, H, country="FR"):
    est = (await client.post(f"{API}/catalog/establishments", headers=H, json={"name": "Bistrot du Port", "country": country, "tax_profile": country, "deposit_pct": 30,
                                                                              "google_review_url": "https://g.page/r/bistrot"})).json()
    await client.put(f"{API}/catalog/establishments/{est['id']}", headers=H, json={**est, "tax_profile": country})
    sat_rule = [{"slot": "soir", "weekdays": [5], "min_spend_mode": "amount", "min_spend": 1500}]
    r = await client.post(f"{API}/catalog/spaces", headers=H, json={"establishment_id": est["id"], "name": {"fr": "Véranda"}, "capacities": {"seated": 40, "standing": 60}, "slot_rules": sat_rule})
    assert r.status_code == 201, r.text
    ver = r.json()
    vou = (await client.post(f"{API}/catalog/spaces", headers=H, json={"establishment_id": est["id"], "name": {"fr": "Salle voûtée"}, "capacities": {"seated": 25}, "combinable_with": [ver["id"]]})).json()
    await client.put(f"{API}/catalog/spaces/{ver['id']}", headers=H, json={**ver, "combinable_with": [vou["id"]]})
    d1 = (await client.post(f"{API}/catalog/dishes", headers=H, json={"name": {"fr": "Velouté"}, "category": "entree", "allergens": ["lait", "inconnu"]})).json()
    d2 = (await client.post(f"{API}/catalog/dishes", headers=H, json={"name": {"fr": "Bœuf"}, "category": "plat", "price": 25})).json()
    d3 = (await client.post(f"{API}/catalog/dishes", headers=H, json={"name": {"fr": "Tarte aux noix"}, "category": "dessert", "allergens": ["fruits_a_coque"]})).json()
    d4 = (await client.post(f"{API}/catalog/dishes", headers=H, json={"name": {"fr": "Sorbet"}, "category": "dessert"})).json()
    assert d1["allergens"] == ["lait"]
    menu = (await client.post(f"{API}/catalog/menus", headers=H, json={"name": {"fr": "Anniversaire"}, "price": 40, "courses": [
        {"name": {"fr": "Entrée"}, "dish_ids": [d1["id"]]}, {"name": {"fr": "Plat"}, "dish_ids": [d2["id"]]}, {"name": {"fr": "Dessert"}, "dish_ids": [d3["id"], d4["id"]]}]})).json()
    wine = (await client.post(f"{API}/catalog/extras", headers=H, json={"name": {"fr": "Forfait vins"}, "kind": "beverage", "unit": "person", "price": 12, "tax_category": "alcohol"})).json()
    fees = (await client.get(f"{API}/catalog/fees", headers=H)).json()
    for f in fees:
        amt = {"corkage": 15, "cake": 2}.get(f["kind"], 0)
        await client.put(f"{API}/catalog/fees/{f['id']}", headers=H, json={**f, "amount": amt})
    pkg = (await client.post(f"{API}/catalog/packages", headers=H, json={"name": {"fr": "Anniversaire"}, "kind": "private_party", "price": 55, "pricing": "per_person"})).json()
    return {"est": est, "ver": ver, "vou": vou, "dishes": [d1, d2, d3, d4], "menu": menu, "wine": wine, "pkg": pkg}


async def test_module_required(client, as_user, platform):
    r = await client.get(f"{API}/dashboard", headers=as_user("alice"))
    assert r.status_code == 403


async def test_full_flow_internal(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H)
    sat = next_saturday()
    block = {"establishment_id": s["est"]["id"], "space_ids": [s["ver"]["id"], s["vou"]["id"]], "date": sat, "slot": "soir", "event_type": "Anniversaire",
             "covers_estimated": 25, "menus": [{"menu_id": s["menu"]["id"]}], "extras": [{"extra_id": s["wine"]["id"]}], "allergies": [{"label": "fruits à coque", "count": 1, "table": "4"}]}
    r = await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Julie", "email": "julie@example.com"}, "block": block})
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    # Espaces combinés : l'un des deux seul est en conflit
    r2 = await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Paul", "email": "paul@example.com"}, "block": {**block, "space_ids": [s["vou"]["id"]]}})
    assert r2.status_code == 409
    d = (await client.get(f"{API}/events/{eid}", headers=H)).json()
    assert d["booking"]["status"] == "option" and d["booking"]["option_expires_at"]
    c = d["calc"]
    assert c["min_spend_complement"] == 200.0  # samedi soir : 1500 de minimum, menus 25 × 40 + vins 25 × 12 = 1300
    assert {t["label"] for t in c["taxes"]} >= {"TVA 10 %", "TVA 20 %"}
    assert d["alerts"] and d["alerts"][0]["dish"] == "Tarte aux noix" and "Sorbet" in d["alerts"][0]["alternatives"]
    q = (await client.post(f"{API}/events/{eid}/quote", headers=H)).json()
    assert q["status"] == "brouillon" and any(l["label"].startswith("Complément minimum") for l in q["lines"])
    assert {l["vat"] for l in q["lines"]} == {10.0, 20.0} and q["deposit_percent"] == 30
    # Nouveau calcul : le brouillon est mis à jour, pas dupliqué
    q2 = (await client.post(f"{API}/events/{eid}/quote", headers=H)).json()
    assert q2["id"] == q["id"]
    # Fiche de fonction versionnée, marquée modifiée après envoi
    v1 = (await client.post(f"{API}/events/{eid}/function-sheet?send=true", headers=H)).json()
    assert v1["version"] == 1
    r = await client.put(f"{API}/events/{eid}/block", headers=H, json={**block, "covers_guaranteed": 34})
    assert r.status_code == 200, r.text
    sheets = (await client.get(f"{API}/events/{eid}/function-sheet", headers=H)).json()
    assert sheets["versions"][0]["changed_since_sent"] is True and sheets["current"]["covers_guaranteed"] == 34
    pdf = await client.get(f"{API}/events/{eid}/function-sheet/pdf", headers=H)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    # Brigade : besoins par ratios repris dans les affectations
    st = (await client.post(f"{API}/events/{eid}/staff/apply-needs", headers=H)).json()
    assert {a["role"]: a["count"] for a in st["assigned"]}["serveur"] == 3
    # Pré-commande interne et menus imprimés
    p = await client.post(f"{API}/events/{eid}/preorders", headers=H, json={"guest_name": "Léa", "table": "3", "choices": [{"course": "Dessert", "dish_id": s["dishes"][2]["id"]}], "allergies": "noix"})
    assert p.status_code == 201
    bad = await client.post(f"{API}/events/{eid}/preorders", headers=H, json={"guest_name": "Tom", "choices": [{"dish_id": "inconnu"}]})
    assert bad.status_code == 400
    assert (await client.get(f"{API}/events/{eid}/menus/pdf", headers=H)).content[:4] == b"%PDF"
    assert (await client.get(f"{API}/events/{eid}/place-cards/pdf", headers=H)).content[:4] == b"%PDF"
    d = (await client.get(f"{API}/events/{eid}", headers=H)).json()
    assert any(a["scope"] == "guest" and a["who"] == "Léa" for a in d["alerts"])
    # Production : portions issues des pré-commandes
    prod = (await client.get(f"{API}/events/{eid}/production", headers=H)).json()
    assert prod["dishes"] == [{"name": "Tarte aux noix", "portions": 1}]
    # Annulation : aperçu puis confirmation (rien d'encaissé)
    prev = (await client.post(f"{API}/events/{eid}/cancel", headers=H, json={})).json()
    assert prev["refund"] == 0 and "cancelled" not in prev
    done = (await client.post(f"{API}/events/{eid}/cancel", headers=H, json={"confirm": True, "reason": "Test"})).json()
    assert done["cancelled"]
    cal = (await client.get(f"{API}/calendar?start={sat}&end={sat}", headers=H)).json()
    assert cal == []


async def test_quebec_taxes_and_untaxed_service(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H, "CA-QC")
    await client.put(f"{API}/catalog/establishments/{s['est']['id']}", headers=H, json={**s["est"], "country": "CA-QC", "tax_profile": "CA-QC", "service_charge": {"mode": "percent", "value": 15, "taxable": False}})
    r = await client.post(f"{API}/estimate", headers=H, json={"establishment_id": s["est"]["id"], "space_ids": [], "date": day(50), "covers_estimated": 10, "menus": [{"menu_id": s["menu"]["id"]}]})
    c = r.json()
    assert {t["label"] for t in c["taxes"]} == {"TPS 5 %", "TVQ 9.975 %"} and c["currency"] == "CAD"
    assert c["service_charge_untaxed"] == 60.0 and c["total_ttc"] == round(400 + 20 + 39.9 + 60, 2)


async def test_public_form_estimate_option_and_isolation(client, as_user, setup, monkeypatch):
    H = as_user("alice")
    s = await seed(client, H)
    form = (await client.post(f"{API}/catalog/forms", headers=H, json={"establishment_id": s["est"]["id"], "online_option": True})).json()
    link = (await client.post(f"{API}/forms/{form['id']}/link", headers=H)).json()
    token = link["url"].rsplit("/", 1)[1]
    assert "<iframe" in link["iframe"]
    cfg = await client.get(f"{PUB}/form/{token}")
    assert cfg.status_code == 200 and {sp["name"]["fr"] for sp in cfg.json()["spaces"]} == {"Véranda", "Salle voûtée"}
    sat = next_saturday()
    est = (await client.post(f"{PUB}/form/{token}/estimate", json={"date": sat, "slot": "soir", "guests": 30, "package_id": s["pkg"]["id"]})).json()
    assert est["available"][0]["name"]["fr"] == "Véranda"
    assert est["estimate"]["from_ttc"] >= 1650 - 10
    # Envoi : contact + événement « Nouvelle demande », option en attente de validation de l'e-mail
    body = {"date": sat, "slot": "soir", "guests": 30, "package_id": s["pkg"]["id"], "event_type": "Anniversaire", "diets": ["sans_gluten"], "allergies": "noix",
            "contact": {"first_name": "Julie", "email": "julie@example.com", "language": "en-US"}, "consent": True, "want_option": True}
    r = await client.post(f"{PUB}/form/{token}/submit", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["option_pending_email"] is True
    assert setup and "Your request" in setup[-1]["subject"]
    opt_url = next(l for l in setup[-1]["text"].split() if "/resto/option/" in l)
    evs = (await client.get(f"{API}/events", headers=H)).json()
    assert len(evs) == 1 and evs[0]["status"] == "demande" and evs[0]["source"] == "online_form"
    cal = (await client.get(f"{API}/calendar?start={sat}&end={sat}", headers=H)).json()
    assert cal == []  # pas d'option tant que l'e-mail n'est pas validé
    ok = (await client.post(f"{PUB}/option/{opt_url.rsplit('/', 1)[1]}")).json()
    assert ok["status"] == "option"
    cal = (await client.get(f"{API}/calendar?start={sat}&end={sat}", headers=H)).json()
    assert len(cal) == 1 and cal[0]["status"] == "option"
    # Une seconde option du même contact le même jour est refusée
    r = await client.post(f"{PUB}/form/{token}/submit", json=body)
    assert r.json()["option_pending_email"] is False
    # L'estimation publique ne montre plus l'espace pris, sans rien révéler de l'autre réservation
    est2 = (await client.post(f"{PUB}/form/{token}/estimate", json={"date": sat, "slot": "soir", "guests": 20})).json()
    assert all(s["ver"]["id"] not in o["space_ids"] for o in est2["available"])
    assert "event_id" not in str(est2) and "Julie" not in str(est2)
    # Cloisonnement : la société B ne voit rien
    assert (await client.get(f"{API}/events", headers=as_user("bob"))).status_code == 403
    await platform_enable(client, ORG_B)
    assert (await client.get(f"{API}/events", headers=as_user("bob"))).json() == []
    # Jeton inconnu
    assert (await client.get(f"{PUB}/form/{'x' * 43}")).status_code == 404


async def platform_enable(client, org_id):
    import tenant_router as tenants
    await tenants.CLUSTERS.control.orgs.update_one({"id": org_id}, {"$set": {"modules": ["restaurant"]}})


async def test_prep_space_guests_and_survey(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H)
    sat = next_saturday()
    block = {"establishment_id": s["est"]["id"], "space_ids": [s["ver"]["id"]], "date": sat, "event_type": "Anniversaire", "covers_estimated": 30, "menus": [{"menu_id": s["menu"]["id"]}]}
    eid = (await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Julie", "email": "julie@example.com"}, "block": block})).json()["id"]
    prep = (await client.post(f"{API}/events/{eid}/links/prep", headers=H)).json()["url"].rsplit("/", 1)[1]
    v = (await client.get(f"{PUB}/prep/{prep}")).json()
    assert v["covers_estimated"] == 30 and v["menus"][0]["courses"][2]["dishes"][0]["name"]["fr"] == "Tarte aux noix"
    r = await client.post(f"{PUB}/prep/{prep}", json={"covers": 34, "allergies": [{"label": "fruits à coque", "count": 1, "table": "4"}], "corkage_bottles": 6, "cake_brought": True, "print_title": "Les 40 ans de Julie"})
    assert r.status_code == 200, r.text
    d = (await client.get(f"{API}/events/{eid}", headers=H)).json()
    labels = {l["label"]: l["qty"] for l in d["calc"]["lines"]}
    assert d["block"]["covers_guaranteed"] == 34 and labels["Droit de bouchon"] == 6 and labels["Droit de gâteau"] == 34
    g = (await client.post(f"{PUB}/prep/{prep}/guests-link")).json()["url"].rsplit("/", 1)[1]
    gv = (await client.get(f"{PUB}/guests/{g}")).json()
    dessert = gv["menus"][0]["courses"][2]["dishes"]
    r = await client.post(f"{PUB}/guests/{g}", json={"guest_name": "Léa", "choices": [{"course": "Dessert", "dish_id": dessert[0]["id"]}], "allergies": "allergie aux noix"})
    assert r.json()["warnings"]
    await client.post(f"{PUB}/guests/{g}", json={"guest_name": "léa", "choices": [{"course": "Dessert", "dish_id": dessert[1]["id"]}]})
    rows = (await client.get(f"{PUB}/prep/{prep}/preorders")).json()
    assert len(rows) == 1 and rows[0]["choices"][0]["dish"] == "Sorbet"
    await client.post(f"{PUB}/prep/{prep}/preorders/{rows[0]['id']}/table", json={"table": "3"})
    assert (await client.get(f"{PUB}/prep/{prep}/menus.pdf")).content[:4] == b"%PDF"
    await client.post(f"{PUB}/prep/{prep}/close-preorders")
    assert (await client.get(f"{PUB}/guests/{g}")).status_code == 404
    # Questionnaire : note ≥ 4 -> lien d'avis Google ; note ≤ 3 -> alerte interne, pas de lien
    sv = (await client.post(f"{API}/events/{eid}/links/survey", headers=H)).json()["url"].rsplit("/", 1)[1]
    r = (await client.post(f"{PUB}/survey/{sv}", json={"score": 5, "comment": "Parfait"})).json()
    assert r["review_url"] == "https://g.page/r/bistrot"
    assert (await client.post(f"{PUB}/survey/{sv}", json={"score": 2})).status_code == 409


async def test_low_survey_no_review_link(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H)
    block = {"establishment_id": s["est"]["id"], "date": day(20), "covers_estimated": 10}
    eid = (await client.post(f"{API}/events", headers=H, json={"block": block})).json()["id"]
    sv = (await client.post(f"{API}/events/{eid}/links/survey", headers=H)).json()["url"].rsplit("/", 1)[1]
    r = (await client.post(f"{PUB}/survey/{sv}", json={"score": 2, "comment": "Froid"})).json()
    assert r["review_url"] is None


async def test_reminders_final_count_and_after_event(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H)
    import tenant_router as tenants
    from core import db
    ev_day = day(7)
    block = {"establishment_id": s["est"]["id"], "date": ev_day, "covers_estimated": 20, "menus": [{"menu_id": s["menu"]["id"]}]}
    eid = (await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Ana", "email": "ana@example.com"}, "block": block})).json()["id"]
    qid = (await client.post(f"{API}/events/{eid}/quote", headers=H)).json()["id"]
    with tenants.org_scope(ORG_A):
        await db.quotes.update_one({"id": qid}, {"$set": {"status": "accepte", "accepted_at": datetime.now(timezone.utc).isoformat()}})
        org = await svc.org_of(ORG_A)
        ev = await db.events.find_one({"id": eid}, {"_id": 0})
        sent = await svc.reminders_for_event(org, ev)
        assert any(x["kind"] == "final_count" for x in sent)
        again = await svc.reminders_for_event(org, ev)
        assert not any(x["kind"] == "final_count" for x in again)  # pas de doublon
        past = {**ev, "restaurant": {**ev["restaurant"], "date": day(-1)}}
        out = await svc.reminders_for_event(org, past)
        assert any(x["kind"] == "after_event" for x in out)
    assert any("/resto/avis/" in m["text"] for m in setup)


async def test_option_expiry_releases_space(client, as_user, setup):
    H = as_user("alice")
    s = await seed(client, H)
    import tenant_router as tenants
    from core import db
    eid = (await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Bo", "email": "bo@example.com"},
                                                               "block": {"establishment_id": s["est"]["id"], "space_ids": [s["ver"]["id"]], "date": day(30), "covers_estimated": 10}})).json()["id"]
    with tenants.org_scope(ORG_A):
        await db.rs_bookings.update_many({"event_id": eid}, {"$set": {"option_expires_at": "2000-01-01T00:00:00+00:00"}})
        n = await svc.expire_options(await svc.org_of(ORG_A))
        assert n == 1
    assert any("expir" in m["subject"].lower() for m in setup)
    r = await client.post(f"{API}/events", headers=H, json={"block": {"establishment_id": s["est"]["id"], "space_ids": [s["ver"]["id"]], "date": day(30), "covers_estimated": 10}})
    assert r.status_code == 201


async def test_costs_hidden_without_right(client, as_user, setup, platform):
    H = as_user("alice")
    await seed(client, H)
    await platform.control.users.insert_one({"user_id": "chef", "email": "chef@test.fr", "name": "Chef", "org_id": ORG_A, "role": "technicien", "env": "preview", "status": "active", "last_login_at": "2999"})
    ing = (await client.post(f"{API}/catalog/ingredients", headers=H, json={"name": "Beurre", "unit": "kg", "purchase_price": 10})).json()
    assert ing["purchase_price"] == 10
    rows = (await client.get(f"{API}/catalog/ingredients", headers=as_user("chef"))).json()
    assert rows and "purchase_price" not in rows[0]
    assert (await client.get(f"{API}/costs", headers=as_user("chef"))).status_code == 403
    assert (await client.post(f"{API}/catalog/ingredients", headers=as_user("chef"), json={"name": "X"})).status_code == 403


async def test_stripe_payment_recorded_and_refund_on_cancel(client, as_user, setup, monkeypatch):
    H = as_user("alice")
    s = await seed(client, H)
    import tenant_router as tenants
    from core import db
    ev_day = day(60)
    block = {"establishment_id": s["est"]["id"], "space_ids": [s["ver"]["id"]], "date": ev_day, "covers_estimated": 20, "menus": [{"menu_id": s["menu"]["id"]}]}
    eid = (await client.post(f"{API}/events", headers=H, json={"client": {"first_name": "Ana", "email": "ana@example.com"}, "block": block})).json()["id"]
    q = (await client.post(f"{API}/events/{eid}/quote", headers=H)).json()
    deposit = round(q["total_ttc"] * 0.30, 2)
    with tenants.org_scope(ORG_A):
        await db.quotes.update_one({"id": q["id"]}, {"$set": {"status": "accepte"}})
        await db.rs_payments.insert_one({"id": "p1", "org_id": ORG_A, "event_id": eid, "quote_id": q["id"], "kind": "deposit", "amount": deposit, "currency": "EUR",
                                         "session_id": "cs_test_1", "account_id": "acct_1", "status": "pending"})
        assert await svc.record_stripe_payment(ORG_A, {"id": "cs_test_1", "amount_total": int(deposit * 100), "payment_intent": "pi_1"})
        assert not await svc.record_stripe_payment(ORG_A, {"id": "cs_test_1", "amount_total": int(deposit * 100)})  # webhook rejoué : ignoré
        inv = await db.invoices.find_one({"event_id": eid, "kind": "acompte"}, {"_id": 0})
        assert inv and inv["paid_amount"] == deposit
    d = (await client.get(f"{API}/events/{eid}", headers=H)).json()
    assert d["booking"]["status"] == "confirmed" and d["event"]["status"] == "confirme" and d["paid"] == deposit
    refunds = []

    async def fake_refund(org_id, pay, amount):
        refunds.append(amount)
        return {"id": "re_1", "amount": amount}
    monkeypatch.setattr(svc, "refund", fake_refund)
    when = (date.today() + timedelta(days=40)).isoformat()  # 20 jours avant : palier 50 %
    prev = (await client.post(f"{API}/events/{eid}/cancel", headers=H, json={"when": when})).json()
    assert prev["retained"] == round(deposit / 2, 2) and prev["refund"] == round(deposit - deposit / 2, 2)
    done = (await client.post(f"{API}/events/{eid}/cancel", headers=H, json={"when": when, "confirm": True})).json()
    assert refunds == [prev["refund"]] and done["manual_refund_due"] == 0


async def test_selected_providers_form_event_and_function_sheet(client, as_user, setup):
    """Prestataires sélectionnés : choisis dans la base Prestataires, proposés sur le formulaire, rattachés à l'événement et à la fiche de fonction."""
    H = as_user("alice")
    s = await seed(client, H)
    cat = (await client.get("/api/provider-categories", headers=H)).json()[0]["key"]
    dj = (await client.post("/api/providers", headers=H, json={"company": "DJ Soleil", "email": "dj@example.com", "phone": "0600000000", "categories": [cat]})).json()
    flo = (await client.post("/api/providers", headers=H, json={"company": "Fleurs & Co", "categories": [cat]})).json()
    r = await client.post(f"{API}/catalog/partners", headers=H, json={"provider_id": dj["id"], "description": {"fr": "Notre DJ maison", "en": "Our house DJ"}, "commission_percent": 10, "conditions": "Accès quai à 17 h"})
    assert r.status_code == 201, r.text
    p_dj = r.json()
    p_flo = (await client.post(f"{API}/catalog/partners", headers=H, json={"provider_id": flo["id"], "show_public": False})).json()
    assert (await client.post(f"{API}/catalog/partners", headers=H, json={"provider_id": dj["id"]})).status_code == 409  # déjà sélectionné
    assert (await client.post(f"{API}/catalog/partners", headers=H, json={"provider_id": "inconnu"})).status_code == 404
    assert (await client.post(f"{API}/catalog/partners", headers=H, json={"establishment_ids": []})).status_code == 422  # prestataire obligatoire
    rows = (await client.get(f"{API}/catalog/partners", headers=H)).json()
    assert {x["name"] for x in rows} == {"DJ Soleil", "Fleurs & Co"} and next(x for x in rows if x["id"] == p_dj["id"])["phone"] == "0600000000"
    assert (await client.put(f"{API}/catalog/partners/{p_dj['id']}", headers=H, json={**p_dj, "commission_percent": 12})).status_code == 200
    # Formulaire public : seuls les partenaires proposés aux clients, sans coordonnées ni conditions internes
    form = (await client.post(f"{API}/catalog/forms", headers=H, json={"establishment_id": s["est"]["id"]})).json()
    token = (await client.post(f"{API}/forms/{form['id']}/link", headers=H)).json()["url"].rsplit("/", 1)[1]
    cfg = (await client.get(f"{PUB}/form/{token}")).json()
    assert [p["name"] for p in cfg["partners"]] == ["DJ Soleil"]
    assert "0600000000" not in str(cfg) and "quai" not in str(cfg) and "commission" not in str(cfg)
    body = {"date": next_saturday(), "slot": "soir", "guests": 30, "contact": {"first_name": "Léa", "email": "lea@example.com"}, "consent": True,
            "partner_ids": [p_dj["id"], p_flo["id"]]}  # un partenaire non public est ignoré
    assert (await client.post(f"{PUB}/form/{token}/submit", json=body)).status_code == 200
    ev = (await client.get(f"{API}/events", headers=H)).json()[0]
    d = (await client.get(f"{API}/events/{ev['id']}", headers=H)).json()
    assert d["block"]["partners"] == [{"partner_id": p_dj["id"], "arrival": "", "status": "choisi_client", "note": ""}]
    assert "DJ Soleil" in d["block"]["notes"]
    # Rattachement interne + fiche de fonction
    blk = {**d["block"], "partners": [{"partner_id": p_dj["id"], "status": "confirme", "arrival": "18:30", "note": "Platines côté bar"}, {"partner_id": p_flo["id"]}]}
    r = await client.put(f"{API}/events/{ev['id']}/block", headers=H, json=blk)
    assert r.status_code == 200, r.text
    sheet = (await client.get(f"{API}/events/{ev['id']}/function-sheet", headers=H)).json()
    names = [p["name"] for p in sheet["current"]["partners"]]
    assert names == ["DJ Soleil", "Fleurs & Co"]
    assert (await client.get(f"{API}/events/{ev['id']}/function-sheet/pdf", headers=H)).status_code == 200
    # Suppression d'une sélection : l'événement reste lisible
    assert (await client.delete(f"{API}/catalog/partners/{p_flo['id']}", headers=H)).status_code in (200, 204)
    sheet = (await client.get(f"{API}/events/{ev['id']}/function-sheet", headers=H)).json()
    assert [p["name"] for p in sheet["current"]["partners"]] == ["DJ Soleil"]
