"""Module Restaurant : pages publiques (sans compte) et webhook Stripe.

/api/public/restaurant/form/{jeton}      formulaire de demande : configuration, estimation instantanée, envoi, option en ligne
/api/public/restaurant/option/{jeton}    validation par e-mail d'une option posée en ligne
/api/public/restaurant/prep/{jeton}      espace de préparation du client : devis, paiement, nombre définitif, allergies, apports, pré-commande
/api/public/restaurant/guests/{jeton}    choix des plats par les invités
/api/public/restaurant/survey/{jeton}    questionnaire de satisfaction
/api/webhooks/stripe-restaurant          paiements Stripe Connect (comptes des sociétés)

Chaque jeton est aléatoire (256 bits), seule son empreinte est stockée (rs_links.token_hash, indexée dans platform.link_index) :
la société est retrouvée par l'empreinte, aucune donnée d'une autre société n'est accessible.
L'estimation publique ne révèle jamais les autres réservations : seuls les espaces libres et adaptés sont listés.
"""
from __future__ import annotations

import logging
import os
from typing import List, Literal, Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field

import restaurant_core as rc
import restaurant_svc as svc
import tenant_router as tenants
from core import db, new_id, now_iso
from security import PROD

router = APIRouter(prefix="/api")
logger = logging.getLogger("restaurant")
PUB = "/public/restaurant"


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


async def _form(token: str) -> tuple:
    link = await svc.resolve(token, "form")
    f = await db.rs_forms.find_one({"org_id": link["org_id"], "id": link["ref_id"]}, {"_id": 0})
    org = await svc.org_of(link["org_id"])
    if not f or not f.get("active", True) or not svc.enabled(org):
        raise HTTPException(404, "Formulaire indisponible")
    est = await db.rs_establishments.find_one({"org_id": link["org_id"], "id": f["establishment_id"]}, {"_id": 0}) or {}
    return link, f, org, est


def _pub_space(s: dict) -> dict:
    return {"id": s["id"], "name": s.get("name"), "description": s.get("description"), "capacities": s.get("capacities"), "photos": (s.get("photos") or [])[:6],
            "indoor": s.get("indoor", True), "kind": s.get("kind"), "amenities": s.get("amenities") or []}


@router.get(PUB + "/form/{token}")
async def form_config(token: str):
    link, f, org, est = await _form(token)
    oid = link["org_id"]
    spaces = [s for s in await svc._all("rs_spaces", oid, {"establishment_id": est.get("id")}) if s.get("active", True) and s.get("kind") != "guest_room_block"]
    pk = [p for p in await svc._all("rs_packages", oid) if p.get("active", True) and (not p.get("establishment_ids") or est.get("id") in p["establishment_ids"])]
    mn = [m for m in await svc._all("rs_menus", oid) if m.get("active", True) and (not m.get("establishment_ids") or est.get("id") in m["establishment_ids"])]
    bv = [x for x in await svc._all("rs_extras", oid, {"kind": "beverage"}) if x.get("active", True)]
    show = f.get("show_prices", True)
    return {"establishment": {"name": est.get("name"), "city": est.get("city"), "logo": est.get("logo"), "color": est.get("color"), "currency": rc.tax_profile(est.get("country") or "FR")["currency"]},
            "form": {k: f.get(k) for k in ("name", "fields", "required", "intro", "estimate_note", "online_option", "option_days", "languages")}, "show_prices": show,
            "spaces": [_pub_space(s) for s in spaces], "event_types": rc.EVENT_TYPES, "slots": list(rc.SLOT_TIMES), "diets": [{"key": k, "label": l} for k, l in rc.DIETS],
            "packages": [{"id": p["id"], "name": p["name"], "visible_content": p.get("visible_content"), "pricing": p.get("pricing"), "layout": p.get("layout"), "slot": p.get("slot"),
                          **({"price": p.get("price")} if show else {})} for p in pk],
            "menus": [{"id": m["id"], "name": m["name"], "description": m.get("description"), **({"price": m.get("price")} if show else {})} for m in mn],
            "beverages": [{"id": x["id"], "name": x["name"], "unit": x.get("unit"), **({"price": x.get("price")} if show else {})} for x in bv],
            "partners": await svc.public_partners(oid, est.get("id")),
            "turnstile_site_key": os.environ.get("TURNSTILE_SITE_KEY", "")}


class EstimateIn(_M):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot: Literal["midi", "soir", "journee", "brunch"] = "soir"
    guests: int = Field(ge=1, le=5000)
    layout: Literal["seated", "banquet", "standing", "theatre", "u_shape"] = "seated"
    package_id: str = Field("", max_length=64)
    menu_id: str = Field("", max_length=64)
    beverage_ids: List[str] = Field([], max_length=6)
    space_ids: List[str] = Field([], max_length=4)


async def _estimate(oid: str, est: dict, f: dict, body: EstimateIn) -> dict:
    if body.date < now_iso()[:10]:
        raise HTTPException(400, "Choisissez une date à venir")
    pk = await db.rs_packages.find_one({"org_id": oid, "id": body.package_id}, {"_id": 0}) if body.package_id else None
    layout = (pk or {}).get("layout") or body.layout
    from routes_restaurant import AvailIn, availability
    av = await availability(oid, AvailIn(establishment_id=est["id"], date=body.date, slot=body.slot, covers=body.guests, layout=layout))
    options = []
    for o in av:
        if "combo" in o:
            if o["combo"]["fits"]:
                options.append({"space_ids": o["combo"]["space_ids"], "name": o["combo"]["name"], "capacity": o["combo"]["capacity"]})
        elif o["free"] and o["fits"]:
            options.append({"space_ids": [o["space"]["id"]], "name": o["space"]["name"], "capacity": o["capacity"]})
    if body.space_ids:
        options.sort(key=lambda o: 0 if set(o["space_ids"]) == set(body.space_ids) else 1)
    closed = any(o.get("closed") for o in av if "space" in o)
    res = {"available": options, "closed": closed, "estimate": None}
    if not options or not f.get("show_prices", True):
        return res
    block = {"establishment_id": est["id"], "space_ids": options[0]["space_ids"], "date": body.date, "slot": body.slot, "layout": layout, "covers": body.guests,
             "package_id": body.package_id, "menus": [{"menu_id": body.menu_id}] if body.menu_id and not body.package_id else [], "extras": [{"extra_id": b} for b in body.beverage_ids]}
    comp = await svc.compute(oid, block)
    res["estimate"] = {**rc.estimate_range(comp["calc"]), "space": options[0]["name"], "note": f.get("estimate_note")}
    return res


@router.post(PUB + "/form/{token}/estimate")
async def form_estimate(token: str, body: EstimateIn):
    link, f, org, est = await _form(token)
    return await _estimate(link["org_id"], est, f, body)


async def _turnstile(token: str, ip: str) -> None:
    secret = os.environ.get("TURNSTILE_SECRET_KEY")
    if not secret:
        if PROD:
            raise HTTPException(503, "Anti-spam non configuré (TURNSTILE_SECRET_KEY)")
        return
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", data={"secret": secret, "response": token or "", "remoteip": ip})
    if not r.json().get("success"):
        raise HTTPException(400, "Vérification anti-spam échouée : rechargez la page et réessayez")


class Contact(_M):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field("", max_length=80)
    email: EmailStr
    phone: str = Field("", max_length=40)
    company: str = Field("", max_length=120)
    language: Literal["fr-FR", "en-US"] = "fr-FR"


class SubmitIn(EstimateIn):
    event_type: str = Field("Autre", max_length=60)
    alt_date: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    budget: Optional[float] = Field(None, ge=0)
    diets: List[str] = Field([], max_length=10)
    allergies: str = Field("", max_length=500)
    providers: str = Field("", max_length=500)
    partner_ids: List[str] = Field([], max_length=20)
    message: str = Field("", max_length=3000)
    contact: Contact
    consent: Literal[True]
    want_option: bool = False
    turnstile_token: str = Field("", max_length=4000)


@router.post(PUB + "/form/{token}/submit")
async def form_submit(token: str, body: SubmitIn, request: Request):
    link, f, org, est = await _form(token)
    oid = link["org_id"]
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()
    await _turnstile(body.turnstile_token, ip)
    ctx = svc.system_ctx(oid, "Formulaire en ligne")
    est_res = await _estimate(oid, est, {**f, "show_prices": True}, body)
    space_ids = est_res["available"][0]["space_ids"] if est_res["available"] else []
    want_option = bool(body.want_option and f.get("online_option") and space_ids)
    if want_option:
        n = await db.rs_bookings.count_documents({"org_id": oid, "date": body.date, "status": "option", "source": "online_form"})
        if n >= int(f.get("max_options_per_day") or 3):
            want_option = False
        email = body.contact.email.lower()
        cids = [c["id"] for c in await db.contacts.find({"org_id": oid, "email": email}, {"_id": 0, "id": 1}).to_list(20)]
        if cids and await db.events.find_one({"org_id": oid, "client_id": {"$in": cids}, "restaurant.date": body.date, "restaurant.online_option": True, "status": {"$nin": ["annule", "perdu"]}}, {"_id": 1}):
            want_option = False
    from routes_restaurant import ClientIn, NewEventIn, RBlock, create_restaurant_event
    pk = await db.rs_packages.find_one({"org_id": oid, "id": body.package_id}, {"_id": 0}) if body.package_id else None
    allergies = [{"label": a.strip()[:160], "count": 1} for a in body.allergies.replace(";", ",").split(",") if a.strip()][:30]
    diets = [{"label": dict(rc.DIETS).get(d, d), "count": 1} for d in body.diets if d in rc.DIET_KEYS]
    picked = [p for p in await svc.public_partners(oid, est["id"]) if p["id"] in body.partner_ids] if body.partner_ids else []
    notes = "\n".join(filter(None, [f"Message : {body.message}" if body.message else "",
                                    "Prestataires partenaires choisis : " + ", ".join(p["name"] for p in picked) if picked else "", f"Date alternative : {body.alt_date}" if body.alt_date else "",
                                    f"Budget indiqué : {body.budget:g}" if body.budget else "", f"Prestataires souhaités : {body.providers}" if body.providers else "",
                                    "Aucun espace disponible ne correspond à la demande (vérifier les alternatives)." if not space_ids else ""]))
    block = RBlock(establishment_id=est["id"], space_ids=space_ids if want_option else [], layout=(pk or {}).get("layout") or body.layout, date=body.date, slot=body.slot,
                   event_type=body.event_type if body.event_type in rc.EVENT_TYPES else "Autre", package_id=body.package_id, covers_estimated=body.guests,
                   menus=[{"menu_id": body.menu_id}] if body.menu_id and not body.package_id else [], extras=[{"extra_id": b} for b in body.beverage_ids],
                   diets=diets, allergies=allergies, notes=notes, partners=[{"partner_id": p["id"], "status": "choisi_client"} for p in picked])
    ev = await create_restaurant_event(ctx, NewEventIn(client=ClientIn(**body.contact.model_dump()), block=block, source="online_form"), booking_status="option")
    upd = {"restaurant.requested_space_ids": space_ids, "restaurant.online_option": want_option}
    await db.events.update_one({"org_id": oid, "id": ev["id"]}, {"$set": upd})
    if want_option:  # l'option n'est réellement posée qu'après validation de l'adresse e-mail
        await db.rs_bookings.update_many({"org_id": oid, "event_id": ev["id"]}, {"$set": {"status": "pending_email", "source": "online_form"}})
    l = svc.lang2(body.contact.language)
    confirm_url = svc.url_for("option", await svc.make_link(oid, "option", ev["id"])) if want_option else ""
    name = est.get("name") or org.get("name", "")
    txt = (f"Hello {body.contact.first_name},\n\nThank you for your request for {body.date} ({body.guests} guests). Our team will get back to you within 24 hours with a quote."
           + (f"\n\nTo hold the space as an option for {f.get('option_days', 3)} days, please confirm your e-mail address: {confirm_url}" if want_option else "") + f"\n\n{name}") if l == "en" else (
           f"Bonjour {body.contact.first_name},\n\nMerci pour votre demande pour le {body.date} ({body.guests} personnes). Notre équipe revient vers vous sous 24 h avec un devis."
           + (f"\n\nPour poser une option de {f.get('option_days', 3)} jours sur l'espace, confirmez votre adresse e-mail : {confirm_url}" if want_option else "") + f"\n\n{name}")
    await svc.mail(org, body.contact.email, ("Your request — " if l == "en" else "Votre demande — ") + name, txt)
    tenants.pin_org(oid)
    await db.notifications.insert_one({"id": new_id(), "org_id": oid, "type": "restaurant", "event_id": ev["id"], "text": f"Nouvelle demande en ligne : {ev['title']}", "read": False, "created_at": now_iso()})
    return {"ok": True, "option_pending_email": want_option, "estimate": est_res.get("estimate") if f.get("show_prices", True) else None}


@router.post(PUB + "/option/{token}")
async def confirm_option(token: str):
    link = await svc.resolve(token, "option")
    oid = link["org_id"]
    b = await db.rs_bookings.find_one({"org_id": oid, "event_id": link["ref_id"], "status": "pending_email"}, {"_id": 0})
    if not b:
        return {"ok": True, "status": "already"}
    ev = await db.events.find_one({"org_id": oid, "id": link["ref_id"]}, {"_id": 0}) or {}
    conf = await svc.check_conflicts(oid, {"space_ids": b["space_ids"], "date": b["date"], "slot": b.get("slot"), "start": b.get("start"), "end": b.get("end")}, ev.get("id"))
    if conf:
        await db.rs_bookings.update_one({"org_id": oid, "id": b["id"]}, {"$set": {"status": "released"}})
        return {"ok": False, "status": "taken"}
    f = await db.rs_forms.find_one({"org_id": oid, "establishment_id": (ev.get("restaurant") or {}).get("establishment_id")}, {"_id": 0}) or {}
    from datetime import datetime, timedelta, timezone
    exp = (datetime.now(timezone.utc) + timedelta(days=int(f.get("option_days") or 3))).isoformat()
    await db.rs_bookings.update_one({"org_id": oid, "id": b["id"]}, {"$set": {"status": "option", "option_expires_at": exp, "email_confirmed_at": now_iso()}})
    await db.rs_links.update_one({"org_id": oid, "id": link["id"]}, {"$set": {"revoked": True}})
    await db.events.update_one({"org_id": oid, "id": ev["id"]}, {"$set": {"restaurant.space_ids": b["space_ids"]},
                                                                 "$push": {"history": {"at": now_iso(), "by": "Client", "action": "Option", "detail": f"Option posée en ligne jusqu'au {exp[:10]}"}}})
    return {"ok": True, "status": "option", "expires_at": exp}


# ---------------------------------------------------------------------------------------------
# Espace de préparation du client
# ---------------------------------------------------------------------------------------------
async def _prep(token: str) -> tuple:
    link = await svc.resolve(token, "prep")
    oid = link["org_id"]
    ev = await db.events.find_one({"org_id": oid, "id": link["ref_id"]}, {"_id": 0})
    if not ev or "restaurant" not in ev:
        raise HTTPException(404, "Lien introuvable")
    return oid, ev


@router.get(PUB + "/prep/{token}")
async def prep_view(token: str):
    oid, ev = await _prep(token)
    b = ev["restaurant"]
    c = await svc.client_of(oid, ev)
    l = svc.lang2(c.get("language"))
    comp = await svc.compute(oid, b, l)
    w = comp["world"]
    q = await db.quotes.find_one({"org_id": oid, "event_id": ev["id"], "deleted_at": None, "status": {"$ne": "refuse"}}, {"_id": 0}, sort=[("created_at", -1)])
    quote_url = ""
    if q and q.get("status") in ("envoye", "accepte", "brouillon") and q.get("status") != "brouillon":
        from core import ensure_link
        quote_url = f"{svc.app_url()}/devis/{await ensure_link('quotes', q)}"
    paid = await svc.paid_total(oid, ev["id"])
    pre = await db.rs_preorders.count_documents({"org_id": oid, "event_id": ev["id"]})
    menus = []
    for m in b.get("menus") or []:
        menu = w["menus"].get(m.get("menu_id"))
        if menu:
            menus.append({"id": menu["id"], "name": menu["name"], "courses": [{"name": cs.get("name"), "choice_count": cs.get("choice_count", 1),
                                                                             "dishes": [{"id": x, "name": w["dishes"][x]["name"], "allergens": w["dishes"][x].get("allergens") or []} for x in cs.get("dish_ids") or [] if x in w["dishes"]]}
                                                                            for cs in menu.get("courses") or []]})
    pol = b.get("cancellation_policy") or w["establishment"].get("cancellation_policy") or rc.DEFAULT_CANCELLATION
    total = float((q or {}).get("total_ttc") or comp["calc"]["total_ttc"])
    deposit_due = rc.r2(max(0.0, total * float((q or {}).get("deposit_percent") or 0) / 100 - paid)) if q and q["status"] == "accepte" else 0
    return {"language": l, "title": ev["title"], "date": b["date"], "slot": b.get("slot"), "establishment": {"name": w["establishment"].get("name"), "color": w["establishment"].get("color"), "logo": w["establishment"].get("logo")},
            "status": ev["status"], "covers_estimated": b.get("covers_estimated"), "covers_guaranteed": b.get("covers_guaranteed"), "guarantee_deadline": b.get("guarantee_deadline"),
            "locked": b.get("guarantee_deadline", "9999") < now_iso()[:10], "allergies": b.get("allergies") or [], "diets": b.get("diets") or [], "corkage_bottles": b.get("corkage_bottles", 0),
            "cake_brought": b.get("cake_brought", False), "service_time": b.get("service_time"), "notes_client": b.get("notes_client", ""), "providers_client": b.get("providers_client", ""),
            "menus": menus, "preorder_enabled": b.get("preorder_enabled", False), "preorders": pre, "quote": {"number": q["number"], "status": q["status"], "total_ttc": q.get("total_ttc"), "url": quote_url} if q else None,
            "paid": paid, "deposit_due": deposit_due, "balance_due": rc.r2(max(0.0, total - paid)) if q and q["status"] == "accepte" else 0,
            "currency": comp["calc"]["currency"], "online_payment": bool((await svc.settings(oid))["stripe"].get("account_id")) and svc.stripe_ready(),
            "cancellation_policy": rc.policy_text(pol, l), "print_title": b.get("print_title", "")}


class PrepIn(_M):
    covers: Optional[int] = Field(None, ge=1, le=20000)
    allergies: List[dict] = Field([], max_length=200)
    diets: List[dict] = Field([], max_length=40)
    corkage_bottles: int = Field(0, ge=0, le=2000)
    cake_brought: bool = False
    service_time: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    notes_client: str = Field("", max_length=3000)
    providers_client: str = Field("", max_length=3000)
    menu_id: str = Field("", max_length=64)
    preorder_enabled: Optional[bool] = None
    print_title: str = Field("", max_length=80)


def _int(v, default: int = 1) -> int:
    try:
        return max(1, min(10000, int(float(v))))
    except (TypeError, ValueError):
        return default


@router.post(PUB + "/prep/{token}")
async def prep_save(token: str, body: PrepIn):
    oid, ev = await _prep(token)
    b = dict(ev["restaurant"])
    locked = b.get("guarantee_deadline", "9999") < now_iso()[:10]
    if body.covers is not None:
        if locked and body.covers < int(b.get("covers_guaranteed") or 0):
            raise HTTPException(409, "La date limite est passée : le nombre garanti ne peut plus être réduit. Contactez l'établissement.")
        b["covers_guaranteed"] = body.covers
    b["allergies"] = [{"label": str(a.get("label", ""))[:160], "count": _int(a.get("count")), "table": str(a.get("table", ""))[:40]} for a in body.allergies if str(a.get("label", "")).strip()]
    b["diets"] = [{"label": str(d.get("label", ""))[:80], "count": _int(d.get("count"))} for d in body.diets if str(d.get("label", "")).strip()]
    b.update(corkage_bottles=body.corkage_bottles, cake_brought=body.cake_brought, notes_client=body.notes_client, providers_client=body.providers_client, print_title=body.print_title)
    if body.service_time:
        b["service_time"] = body.service_time
    if body.menu_id:
        if body.menu_id not in {m["id"] for m in await svc._all("rs_menus", oid)}:
            raise HTTPException(404, "Menu introuvable")
        b["menus"] = [{"menu_id": body.menu_id, "qty": 0}]
    if body.preorder_enabled is not None:
        b["preorder_enabled"] = body.preorder_enabled
    ctx = svc.system_ctx(oid, "Client (espace de préparation)")
    from routes_restaurant import save_block, _notify_staff
    ev_full = await db.events.find_one({"org_id": oid, "id": ev["id"]}, {"_id": 0})
    await save_block(ctx, ev_full, b, force=True)
    # Les frais déclenchés (bouteilles apportées, gâteau…) et le nombre garanti changent le devis : une révision est préparée en brouillon par l'équipe
    await _notify_staff(ctx, ev["id"], f"Le client a mis à jour sa préparation : {ev['title']} (vérifier le devis)")
    return await prep_view(token)


@router.post(PUB + "/prep/{token}/guests-link")
async def prep_guests_link(token: str):
    oid, ev = await _prep(token)
    if not ev["restaurant"].get("menus"):
        raise HTTPException(400, "Choisissez d'abord le menu")
    await db.events.update_one({"org_id": oid, "id": ev["id"]}, {"$set": {"restaurant.preorder_enabled": True}})
    t = await svc.make_link(oid, "guests", ev["id"])
    return {"url": svc.url_for("guests", t)}


@router.get(PUB + "/prep/{token}/preorders")
async def prep_preorders(token: str):
    oid, ev = await _prep(token)
    w = await svc.world(oid)
    rows = await db.rs_preorders.find({"org_id": oid, "event_id": ev["id"]}, {"_id": 0}).sort([("table", 1), ("guest_name", 1)]).to_list(5000)
    return [{"id": p["id"], "guest_name": p["guest_name"], "table": p.get("table", ""), "allergies": p.get("allergies", ""),
             "choices": [{"course": ch.get("course"), "dish": rc.name_of(w["dishes"].get(ch.get("dish_id")) or {})} for ch in p.get("choices") or []]} for p in rows]


class TableIn(_M):
    table: str = Field("", max_length=40)


@router.post(PUB + "/prep/{token}/preorders/{pid}/table")
async def prep_set_table(token: str, pid: str, body: TableIn):
    oid, ev = await _prep(token)
    r = await db.rs_preorders.update_one({"org_id": oid, "event_id": ev["id"], "id": pid}, {"$set": {"table": body.table}})
    if not r.matched_count:
        raise HTTPException(404, "Invité introuvable")
    return {"ok": True}


@router.post(PUB + "/prep/{token}/close-preorders")
async def prep_close(token: str):
    oid, ev = await _prep(token)
    await db.rs_links.update_many({"org_id": oid, "kind": "guests", "ref_id": ev["id"]}, {"$set": {"revoked": True}})
    n = await db.rs_preorders.count_documents({"org_id": oid, "event_id": ev["id"]})
    return {"ok": True, "guests": n}


@router.post(PUB + "/prep/{token}/pay")
async def prep_pay(token: str, kind: Literal["deposit", "balance"] = "deposit"):
    oid, ev = await _prep(token)
    from routes_restaurant import _pay_link
    return await _pay_link(oid, ev, kind)


@router.get(PUB + "/prep/{token}/menus.pdf")
async def prep_menus_pdf(token: str):
    oid, ev = await _prep(token)
    from routes_restaurant import menu_pdf_bytes
    return Response(await menu_pdf_bytes(oid, ev), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="menus.pdf"'})


@router.get(PUB + "/prep/{token}/place-cards.pdf")
async def prep_cards_pdf(token: str):
    oid, ev = await _prep(token)
    from routes_restaurant import cards_pdf_bytes
    return Response(await cards_pdf_bytes(oid, ev), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="marque-places.pdf"'})


# ---------------------------------------------------------------------------------------------
# Pré-commande des invités
# ---------------------------------------------------------------------------------------------
async def _guests(token: str) -> tuple:
    link = await svc.resolve(token, "guests")
    oid = link["org_id"]
    ev = await db.events.find_one({"org_id": oid, "id": link["ref_id"]}, {"_id": 0})
    if not ev or "restaurant" not in ev:
        raise HTTPException(404, "Lien introuvable")
    if ev["restaurant"].get("guarantee_deadline", "9999") < now_iso()[:10] or ev["restaurant"]["date"] < now_iso()[:10]:
        raise HTTPException(410, "Les choix sont clos pour cet événement")
    return oid, ev


@router.get(PUB + "/guests/{token}")
async def guests_view(token: str):
    oid, ev = await _guests(token)
    w = await svc.world(oid, ev["restaurant"].get("establishment_id"))
    c = await svc.client_of(oid, ev)
    menus = []
    for m in ev["restaurant"].get("menus") or []:
        menu = w["menus"].get(m.get("menu_id"))
        if menu:
            menus.append({"name": menu["name"], "courses": [{"name": cs.get("name"), "dishes": [{"id": x, "name": w["dishes"][x]["name"], "description": w["dishes"][x].get("description"),
                                                                                                  "allergens": w["dishes"][x].get("allergens") or [], "diets": w["dishes"][x].get("diets") or []}
                                                                                                 for x in cs.get("dish_ids") or [] if x in w["dishes"]]} for cs in menu.get("courses") or []]})
    return {"language": svc.lang2(c.get("language")), "title": ev["restaurant"].get("print_title") or ev["title"], "date": ev["restaurant"]["date"],
            "establishment": w["establishment"].get("name"), "color": w["establishment"].get("color"), "menus": menus, "allergens": [{"key": k, "fr": f, "en": e} for k, f, e in rc.ALLERGENS],
            "deadline": ev["restaurant"].get("guarantee_deadline")}


@router.post(PUB + "/guests/{token}")
async def guests_submit(token: str, request: Request):
    oid, ev = await _guests(token)
    from routes_restaurant import PreorderIn, validate_preorder
    body = PreorderIn(**(await request.json()))
    d = await validate_preorder(oid, ev["restaurant"], body)
    same = await db.rs_preorders.find_one({"org_id": oid, "event_id": ev["id"], "guest_name": {"$regex": f"^{__import__('re').escape(body.guest_name.strip())}$", "$options": "i"}}, {"_id": 0, "id": 1})
    if same:
        await db.rs_preorders.update_one({"org_id": oid, "id": same["id"]}, {"$set": {**d, "updated_at": now_iso()}})
    else:
        if await db.rs_preorders.count_documents({"org_id": oid, "event_id": ev["id"]}) >= 2000:
            raise HTTPException(400, "Nombre maximal d'invités atteint")
        await db.rs_preorders.insert_one({"id": new_id(), "org_id": oid, "event_id": ev["id"], **d, "submitted_at": now_iso(), "by": "invité"})
    w = await svc.world(oid)
    alerts = rc.allergy_alerts({"menus": []}, w["menus"], w["dishes"], [d])
    return {"ok": True, "warnings": [f"{a['dish']} contient : {', '.join(a['allergens'])}" for a in alerts]}


# ---------------------------------------------------------------------------------------------
# Questionnaire de satisfaction
# ---------------------------------------------------------------------------------------------
@router.get(PUB + "/survey/{token}")
async def survey_view(token: str):
    link = await svc.resolve(token, "survey")
    oid = link["org_id"]
    ev = await db.events.find_one({"org_id": oid, "id": link["ref_id"]}, {"_id": 0}) or {}
    s = await db.rs_surveys.find_one({"org_id": oid, "event_id": link["ref_id"]}, {"_id": 0}) or {}
    est = await db.rs_establishments.find_one({"org_id": oid, "id": (ev.get("restaurant") or {}).get("establishment_id")}, {"_id": 0}) or {}
    c = await svc.client_of(oid, ev)
    return {"language": svc.lang2(c.get("language")), "establishment": est.get("name"), "title": ev.get("title"), "done": bool(s.get("submitted_at")),
            "review_url": est.get("google_review_url") if s.get("review_link_shown") else None}


class SurveyIn(_M):
    score: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=3000)


@router.post(PUB + "/survey/{token}")
async def survey_submit(token: str, body: SurveyIn):
    link = await svc.resolve(token, "survey")
    oid = link["org_id"]
    s = await db.rs_surveys.find_one({"org_id": oid, "event_id": link["ref_id"]}, {"_id": 0})
    if s and s.get("submitted_at"):
        raise HTTPException(409, "Merci, votre avis a déjà été enregistré")
    ev = await db.events.find_one({"org_id": oid, "id": link["ref_id"]}, {"_id": 0}) or {}
    est = await db.rs_establishments.find_one({"org_id": oid, "id": (ev.get("restaurant") or {}).get("establishment_id")}, {"_id": 0}) or {}
    show = body.score >= 4 and bool(est.get("google_review_url"))
    await db.rs_surveys.update_one({"org_id": oid, "event_id": link["ref_id"]}, {"$set": {"score": body.score, "comment": body.comment, "submitted_at": now_iso(), "review_link_shown": show},
                                                                                 "$setOnInsert": {"id": new_id(), "created_at": now_iso()}}, upsert=True)
    if body.score <= 3:
        await db.notifications.insert_one({"id": new_id(), "org_id": oid, "type": "restaurant", "event_id": link["ref_id"], "read": False, "created_at": now_iso(),
                                           "text": f"Avis client {body.score}/5 sur « {ev.get('title', '')} » : {body.comment[:200]}"})
    return {"ok": True, "review_url": est.get("google_review_url") if show else None}


# ---------------------------------------------------------------------------------------------
# Webhook Stripe Connect
# ---------------------------------------------------------------------------------------------
@router.post("/webhooks/stripe-restaurant")
async def stripe_webhook(request: Request):
    secret = os.environ.get("STRIPE_CONNECT_WEBHOOK_SECRET")
    if not secret or not svc.stripe_ready():
        raise HTTPException(503, "Webhook Stripe non configuré")
    payload, sig = await request.body(), request.headers.get("stripe-signature", "")
    try:
        evt = svc._stripe().Webhook.construct_event(payload, sig, secret)
    except Exception:
        raise HTTPException(400, "Signature Stripe invalide")
    if await db.webhook_events.find_one({"_id": f"stripe:{evt['id']}"}):
        return {"ok": True, "duplicate": True}
    await db.webhook_events.insert_one({"_id": f"stripe:{evt['id']}", "at": now_iso()})
    if evt["type"] in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        sess = evt["data"]["object"]
        if sess.get("payment_status") not in ("paid", "no_payment_required"):
            return {"ok": True}
        org_id = (sess.get("metadata") or {}).get("org_id")
        if not org_id or not await db.orgs.find_one({"id": org_id}, {"_id": 1}):
            logger.warning("Webhook Stripe sans société : %s", sess.get("id"))
            return {"ok": True}
        with tenants.org_scope(org_id):
            pay = await db.rs_payments.find_one({"org_id": org_id, "session_id": sess["id"]}, {"_id": 0})
            if not pay or pay.get("account_id") != evt.get("account"):  # la session doit avoir été créée par cette société, sur son compte
                logger.warning("Webhook Stripe : session inconnue ou compte différent (%s)", sess.get("id"))
                return {"ok": True}
            await svc.record_stripe_payment(org_id, sess)
    elif evt["type"] == "account.updated":
        acct = evt["data"]["object"]
        org_id = (acct.get("metadata") or {}).get("org_id")
        if org_id and await db.orgs.find_one({"id": org_id}, {"_id": 1}):
            with tenants.org_scope(org_id):
                await db.rs_settings.update_one({"org_id": org_id, "id": "settings", "stripe.account_id": acct["id"]},
                                                {"$set": {"stripe.status": "active" if acct.get("charges_enabled") else "pending"}})
    return {"ok": True}
