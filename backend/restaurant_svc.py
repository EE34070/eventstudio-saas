"""Module Restaurant : services partagés entre l'espace interne et les pages publiques.

Chargement des référentiels de la société, calcul d'un événement, réservations d'espaces, liens publics à jeton,
envoi d'e-mails, paiement Stripe Connect (compte Stripe propre à chaque société), relances automatiques.
Toutes les collections sont préfixées « rs_ » et vivent dans la base de la société active.
"""
from __future__ import annotations

import html
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

import restaurant_core as rc
from core import Ctx, db, new_id, now_iso
from security import sha256

logger = logging.getLogger("restaurant")

INDEXES = {
    "rs_establishments": [[("org_id", 1), ("id", 1)]], "rs_spaces": [[("org_id", 1), ("establishment_id", 1)]],
    "rs_bookings": [[("org_id", 1), ("date", 1)], [("org_id", 1), ("event_id", 1)]], "rs_dishes": [[("org_id", 1), ("category", 1)]],
    "rs_menus": [[("org_id", 1), ("id", 1)]], "rs_extras": [[("org_id", 1), ("id", 1)]], "rs_packages": [[("org_id", 1), ("id", 1)]],
    "rs_fees": [[("org_id", 1), ("establishment_id", 1)]], "rs_ingredients": [[("org_id", 1), ("name", 1)]], "rs_recipes": [[("org_id", 1), ("id", 1)]],
    "rs_forms": [[("org_id", 1), ("establishment_id", 1)]], "rs_links": [[("token_hash", 1)], [("org_id", 1), ("ref_id", 1), ("kind", 1)]],
    "rs_preorders": [[("org_id", 1), ("event_id", 1)]], "rs_function_sheets": [[("org_id", 1), ("event_id", 1), ("version", -1)]],
    "rs_reminder_logs": [[("org_id", 1), ("event_id", 1), ("key", 1)]], "rs_surveys": [[("org_id", 1), ("event_id", 1)]],
    "rs_payments": [[("org_id", 1), ("event_id", 1)], [("session_id", 1)]],
}
CATALOG = {"establishments": "rs_establishments", "spaces": "rs_spaces", "dishes": "rs_dishes", "menus": "rs_menus", "extras": "rs_extras",
           "packages": "rs_packages", "fees": "rs_fees", "ingredients": "rs_ingredients", "recipes": "rs_recipes", "forms": "rs_forms", "partners": "rs_partners"}
LINK_DAYS = {"form": 3650, "prep": 400, "guests": 120, "survey": 60, "option": 7}


def app_url() -> str:
    return (os.environ.get("APP_URL") or os.environ.get("FRONTEND_URL") or "").rstrip("/")


async def org_of(org_id: str) -> dict:
    return await db.orgs.find_one({"id": org_id}, {"_id": 0}) or {}


def enabled(org: dict) -> bool:
    return rc.MODULE in (org.get("modules") or [])


async def settings(org_id: str) -> dict:
    s = await db.rs_settings.find_one({"org_id": org_id, "id": "settings"}, {"_id": 0}) or {}
    return {"tax_overrides": s.get("tax_overrides") or {}, "ratios": s.get("ratios") or rc.DEFAULT_RATIOS, "reminders": s.get("reminders") or {},
            "hourly_costs": s.get("hourly_costs") or {}, "food_cost_alert": float(s.get("food_cost_alert") or 30), "stripe": s.get("stripe") or {}}


def system_ctx(org_id: str, name: str = "Système (module Restaurant)") -> Ctx:
    return Ctx({"org_id": org_id, "role": "admin", "user_id": "system-restaurant", "name": name})


# ---------------------------------------------------------------------------------------------
# Référentiels et calcul
# ---------------------------------------------------------------------------------------------
async def _all(coll: str, org_id: str, f: dict | None = None) -> list:
    return await db[coll].find({"org_id": org_id, "deleted": {"$ne": True}, **(f or {})}, {"_id": 0}).to_list(5000)


async def decorate_partners(org_id: str, rows: list, contact: bool = False) -> list:
    """Ajoute nom, métiers (et coordonnées en interne) de la fiche Prestataires à chaque prestataire sélectionné."""
    import providers_core as pc
    from routes_main import contact_name
    profs = {p["id"]: p for p in await _all("provider_profiles", org_id, {"id": {"$in": [r.get("provider_id") for r in rows]}})}
    cons = {c["id"]: c for c in await _all("contacts", org_id, {"id": {"$in": [p.get("contact_id") for p in profs.values()]}})}
    labs = await pc.labels(org_id)
    for r in rows:
        p = profs.get(r.get("provider_id")) or {}
        c = cons.get(p.get("contact_id")) or {}
        r["name"] = p.get("stage_name") or (contact_name(c) if c else "Prestataire supprimé")
        r["categories"] = [labs.get(k, k) for k in p.get("categories") or []]
        r["missing"] = not p
        if contact:
            r.update(email=c.get("email", ""), phone=c.get("phone", ""), website=p.get("website", "") or c.get("website", ""))
    return rows


async def public_partners(org_id: str, establishment_id: str) -> list:
    rows = [r for r in await _all("rs_partners", org_id, {"active": {"$ne": False}, "show_public": {"$ne": False}})
            if not r.get("establishment_ids") or establishment_id in r["establishment_ids"]]
    rows.sort(key=lambda r: (r.get("order") or 0, r.get("created_at") or ""))
    return [{"id": r["id"], "name": r["name"], "categories": r["categories"], "description": r.get("description")}
            for r in await decorate_partners(org_id, rows) if not r["missing"]]


async def world(org_id: str, establishment_id: str | None = None) -> dict:
    est = await db.rs_establishments.find_one({"org_id": org_id, "id": establishment_id}, {"_id": 0}) if establishment_id else None
    spaces = await _all("rs_spaces", org_id)
    fees = await _all("rs_fees", org_id, {"establishment_id": establishment_id} if establishment_id else {})
    return {"establishment": est or {}, "spaces": spaces, "menus": {m["id"]: m for m in await _all("rs_menus", org_id)},
            "extras": {x["id"]: x for x in await _all("rs_extras", org_id)}, "packages": {p["id"]: p for p in await _all("rs_packages", org_id)},
            "fees": fees, "dishes": {d["id"]: d for d in await _all("rs_dishes", org_id)}, "service_charge": (est or {}).get("service_charge") or {}}


async def profile(org_id: str, est: dict) -> dict:
    st = await settings(org_id)
    return rc.tax_profile(est.get("country") or "FR", st["tax_overrides"])


def calc_block(block: dict, w: dict, prof: dict, lang: str = "fr") -> dict:
    b = {**block, "covers": block.get("covers_guaranteed") or block.get("covers_estimated") or block.get("covers") or 0}
    return rc.event_lines(b, w, prof, lang)


async def compute(org_id: str, block: dict, lang: str = "fr") -> dict:
    w = await world(org_id, block.get("establishment_id"))
    prof = await profile(org_id, w["establishment"])
    return {"calc": calc_block(block, w, prof, lang), "world": w, "profile": prof}


# ---------------------------------------------------------------------------------------------
# Réservations d'espaces
# ---------------------------------------------------------------------------------------------
def times_of(block: dict) -> tuple:
    s, e = rc.SLOT_TIMES.get(block.get("slot") or "soir", ("19:00", "23:30"))
    return block.get("start") or s, block.get("end") or e


async def check_conflicts(org_id: str, block: dict, exclude_event: str | None = None) -> list:
    if not block.get("space_ids") or not block.get("date"):
        return []
    start, end = times_of(block)
    bookings = await _all("rs_bookings", org_id, {"date": block["date"]})
    spaces = await _all("rs_spaces", org_id)
    return rc.conflicts({"space_ids": block["space_ids"], "date": block["date"], "start": start, "end": end}, bookings, spaces, exclude_event)


async def sync_booking(org_id: str, event_id: str, block: dict, status: str | None = None, source: str = "internal") -> dict | None:
    """Une réservation par événement : créée, déplacée ou libérée avec le bloc Restaurant."""
    cur = await db.rs_bookings.find_one({"org_id": org_id, "event_id": event_id, "status": {"$in": ["option", "confirmed", "pending_email"]}}, {"_id": 0})
    if not block.get("space_ids") or not block.get("date"):
        if cur:
            await db.rs_bookings.update_one({"org_id": org_id, "id": cur["id"]}, {"$set": {"status": "released", "updated_at": now_iso()}})
        return None
    start, end = times_of(block)
    st = status or (cur or {}).get("status") or "option"
    est = await db.rs_establishments.find_one({"org_id": org_id, "id": block.get("establishment_id")}, {"_id": 0}) or {}
    days = int(est.get("option_days") or 3)
    data = {"space_ids": block["space_ids"], "date": block["date"], "start": start, "end": end, "slot": block.get("slot"), "status": st,
            "establishment_id": block.get("establishment_id"), "updated_at": now_iso()}
    if st == "option" and not (cur or {}).get("option_expires_at"):
        data["option_expires_at"] = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    if st == "confirmed":
        data["option_expires_at"] = None
    if cur:
        await db.rs_bookings.update_one({"org_id": org_id, "id": cur["id"]}, {"$set": data})
        return {**cur, **data}
    doc = {"id": new_id(), "org_id": org_id, "event_id": event_id, "source": source, "created_at": now_iso(), **data}
    await db.rs_bookings.insert_one({**doc})
    return doc


async def booking_of(org_id: str, event_id: str) -> dict | None:
    return await db.rs_bookings.find_one({"org_id": org_id, "event_id": event_id, "status": {"$in": ["option", "confirmed", "pending_email"]}}, {"_id": 0})


# ---------------------------------------------------------------------------------------------
# Liens publics à jeton (empreinte SHA-256 indexée dans platform.link_index)
# ---------------------------------------------------------------------------------------------
async def make_link(org_id: str, kind: str, ref_id: str, extra: dict | None = None, revoke_previous: bool = True) -> str:
    token = secrets.token_urlsafe(32)
    if revoke_previous:
        await db.rs_links.update_many({"org_id": org_id, "kind": kind, "ref_id": ref_id, "revoked": {"$ne": True}}, {"$set": {"revoked": True}})
    await db.rs_links.insert_one({"id": new_id(), "org_id": org_id, "kind": kind, "ref_id": ref_id, "token_hash": sha256(token), "revoked": False,
                                  "expires_at": (datetime.now(timezone.utc) + timedelta(days=LINK_DAYS.get(kind, 30))).isoformat(), "created_at": now_iso(), **(extra or {})})
    return token


async def resolve(token: str, kind: str) -> dict:
    """Retrouve un lien public (et épingle sa société). Introuvable, révoqué ou expiré : 404 / 410."""
    if not token or not (30 <= len(token) <= 64):
        raise HTTPException(404, "Lien introuvable")
    link = await db.rs_links.find_one({"token_hash": sha256(token)}, {"_id": 0})
    if not link or link.get("kind") != kind or link.get("revoked"):
        raise HTTPException(404, "Lien introuvable")
    if (link.get("expires_at") or "9999") < now_iso():
        raise HTTPException(410, "Ce lien a expiré. Contactez l'établissement pour en recevoir un nouveau.")
    return link


def url_for(kind: str, token: str) -> str:
    path = {"form": "resto/demande", "prep": "resto/preparation", "guests": "resto/invites", "survey": "resto/avis", "option": "resto/option"}[kind]
    return f"{app_url()}/{path}/{token}"


# ---------------------------------------------------------------------------------------------
# E-mails : boîte Gmail connectée de la société, sinon fournisseur d'e-mails de la plateforme
# ---------------------------------------------------------------------------------------------
async def mail(org: dict, to: str, subject: str, text: str) -> bool:
    if not to:
        return False
    try:
        acc = await db.channel_accounts.find_one({"org_id": org["id"], "channel": "gmail", "status": "connected"}, {"_id": 0})
        if acc:
            import messaging_core as mc
            await mc.send_mail(acc, org, to, subject, text)
            return True
        import emailer
        body = "<br>".join(html.escape(l) for l in text.split("\n"))
        await emailer.send_email(to=to, subject=subject, html=f"<div style='font-family:Arial,sans-serif;font-size:14px'>{body}</div>")
        return True
    except Exception as exc:  # jamais bloquant : l'envoi raté est journalisé et visible dans le journal des relances
        logger.warning("E-mail Restaurant non envoyé à %s : %s", to, exc)
        return False


async def client_of(org_id: str, ev: dict) -> dict:
    return await db.contacts.find_one({"org_id": org_id, "id": ev.get("client_id")}, {"_id": 0}) or {} if ev.get("client_id") else {}


def lang2(x: str | None) -> str:
    return "en" if (x or "fr").lower().startswith("en") else "fr"


# ---------------------------------------------------------------------------------------------
# Stripe Connect (comptes Standard : l'argent va directement sur le compte Stripe du restaurant)
# ---------------------------------------------------------------------------------------------
def stripe_ready() -> bool:
    return bool(os.environ.get("STRIPE_SECRET_KEY"))


def _stripe():
    import stripe
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    return stripe


async def stripe_connect_link(org_id: str, return_url: str) -> dict:
    if not stripe_ready():
        raise HTTPException(503, "Paiement en ligne non configuré sur le serveur (STRIPE_SECRET_KEY)")
    st = await settings(org_id)
    s = _stripe()
    acct = (st["stripe"] or {}).get("account_id")
    if not acct:
        a = await run_in_threadpool(lambda: s.Account.create(type="standard", metadata={"org_id": org_id}))
        acct = a["id"]
        await db.rs_settings.update_one({"org_id": org_id, "id": "settings"}, {"$set": {"stripe": {"account_id": acct, "status": "pending", "created_at": now_iso()}}}, upsert=True)
    link = await run_in_threadpool(lambda: s.AccountLink.create(account=acct, refresh_url=return_url, return_url=return_url, type="account_onboarding"))
    return {"url": link["url"], "account_id": acct}


async def stripe_status(org_id: str) -> dict:
    st = (await settings(org_id))["stripe"] or {}
    acct = st.get("account_id")
    if not acct:
        return {"configured": stripe_ready(), "connected": False}
    if not stripe_ready():
        return {"configured": False, "connected": False, "account_id": acct}
    a = await run_in_threadpool(lambda: _stripe().Account.retrieve(acct))
    ok = bool(a.get("charges_enabled"))
    await db.rs_settings.update_one({"org_id": org_id, "id": "settings"}, {"$set": {"stripe.status": "active" if ok else "pending"}})
    return {"configured": True, "connected": ok, "account_id": acct, "details_submitted": bool(a.get("details_submitted"))}


async def checkout(org_id: str, ev: dict, quote: dict, kind: str, amount: float, currency: str, success_url: str, cancel_url: str, email: str = "") -> dict:
    """Session Stripe Checkout sur le compte connecté de la société. kind : deposit | balance."""
    if not stripe_ready():
        raise HTTPException(503, "Paiement en ligne non configuré sur le serveur (STRIPE_SECRET_KEY)")
    acct = ((await settings(org_id))["stripe"] or {}).get("account_id")
    if not acct:
        raise HTTPException(409, "Le paiement en ligne n'est pas encore activé par l'établissement")
    if amount <= 0:
        raise HTTPException(400, "Aucun montant à payer")
    label = ("Acompte" if kind == "deposit" else "Solde") + f" — {quote.get('number', '')} — {ev.get('title', '')}"
    meta = {"org_id": org_id, "event_id": ev["id"], "quote_id": quote["id"], "kind": kind}
    s = _stripe()
    sess = await run_in_threadpool(lambda: s.checkout.Session.create(
        mode="payment", customer_email=email or None, success_url=success_url, cancel_url=cancel_url, metadata=meta,
        payment_intent_data={"metadata": meta},
        line_items=[{"quantity": 1, "price_data": {"currency": currency.lower(), "unit_amount": int(round(amount * 100)), "product_data": {"name": label[:250]}}}],
        stripe_account=acct))
    await db.rs_payments.insert_one({"id": new_id(), "org_id": org_id, "event_id": ev["id"], "quote_id": quote["id"], "kind": kind, "amount": rc.r2(amount),
                                     "currency": currency, "session_id": sess["id"], "account_id": acct, "status": "pending", "created_at": now_iso()})
    return {"url": sess["url"], "session_id": sess["id"]}


async def refund(org_id: str, pay: dict, amount: float) -> dict:
    if not stripe_ready():
        raise HTTPException(503, "Paiement en ligne non configuré sur le serveur (STRIPE_SECRET_KEY)")
    s = _stripe()
    r = await run_in_threadpool(lambda: s.Refund.create(payment_intent=pay["payment_intent"], amount=int(round(amount * 100)), stripe_account=pay["account_id"]))
    return {"id": r["id"], "amount": rc.r2(amount)}


async def paid_total(org_id: str, event_id: str) -> float:
    """Encaissé sur l'événement : paiements des factures (toutes méthodes) ; à défaut, paiements Stripe enregistrés."""
    invs = await db.invoices.find({"org_id": org_id, "event_id": event_id, "deleted_at": None, "kind": {"$in": ["acompte", "solde"]}}, {"_id": 0, "paid_amount": 1}).to_list(50)
    if invs:
        return rc.r2(sum(i.get("paid_amount") or 0 for i in invs))
    pays = await db.rs_payments.find({"org_id": org_id, "event_id": event_id, "status": "paid"}, {"_id": 0, "amount": 1, "refunded": 1}).to_list(50)
    return rc.r2(sum((p.get("amount") or 0) - (p.get("refunded") or 0) for p in pays))


async def record_stripe_payment(org_id: str, session: dict) -> bool:
    """Webhook checkout.session.completed : facture d'acompte (ou de solde) créée si besoin, paiement inscrit, événement confirmé."""
    pay = await db.rs_payments.find_one({"org_id": org_id, "session_id": session["id"]}, {"_id": 0})
    if not pay or pay.get("status") == "paid":
        return False
    amount = rc.r2((session.get("amount_total") or 0) / 100)
    await db.rs_payments.update_one({"org_id": org_id, "id": pay["id"]}, {"$set": {"status": "paid", "paid_at": now_iso(), "payment_intent": session.get("payment_intent"), "amount": amount}})
    ctx = system_ctx(org_id, "Paiement en ligne (Stripe)")
    from routes_billing import InvoiceFromQuote, PaymentIn, _set_payments, quote_to_invoice
    kind = "acompte" if pay["kind"] == "deposit" else "solde"
    inv = await db.invoices.find_one({"org_id": org_id, "quote_id": pay["quote_id"], "kind": kind, "deleted_at": None}, {"_id": 0})
    try:
        if not inv:
            inv = await quote_to_invoice(pay["quote_id"], InvoiceFromQuote(kind=kind), ctx)
        p = {"id": new_id(), **PaymentIn(amount=min(amount, inv["balance_due"]) or amount, date=now_iso()[:10], method="carte (Stripe)", reference=session["id"][:120]).model_dump(), "by": ctx.member["name"], "at": now_iso()}
        if inv["balance_due"] > 0:
            await _set_payments(ctx, inv, inv["payments"] + [p], f"{p['amount']:.2f} encaissés en ligne (Stripe)")
    except HTTPException as exc:
        logger.error("Paiement Stripe %s : facture non créée (%s)", session["id"], exc.detail)
    ev = await db.events.find_one({"org_id": org_id, "id": pay["event_id"]}, {"_id": 0}) or {}
    block = ev.get("restaurant") or {}
    await sync_booking(org_id, pay["event_id"], block, status="confirmed")
    if ev.get("status") in ("demande", "devis_envoye"):
        await db.events.update_one({"org_id": org_id, "id": ev["id"]}, {"$set": {"status": "confirme", "updated_at": now_iso()}})
    await db.events.update_one({"org_id": org_id, "id": ev["id"]}, {"$push": {"history": {"at": now_iso(), "by": "Paiement en ligne", "action": "Paiement", "detail": f"{amount:.2f} payés par carte ({pay['kind']})"}}})
    org = await org_of(org_id)
    c = await client_of(org_id, ev)
    l = lang2(c.get("language"))
    await mail(org, c.get("email", ""), ("Payment received — " if l == "en" else "Paiement reçu — ") + ev.get("title", ""),
               (f"Hello,\n\nWe have received your payment of {amount:.2f}. Your booking on {block.get('date', '')} is confirmed.\n\n{org.get('name', '')}" if l == "en" else
                f"Bonjour,\n\nNous avons bien reçu votre paiement de {amount:.2f}. Votre réservation du {block.get('date', '')} est confirmée.\n\n{org.get('name', '')}"))
    return True


# ---------------------------------------------------------------------------------------------
# Relances automatiques (tâche planifiée, une passe par société)
# ---------------------------------------------------------------------------------------------
TEMPLATES = {
    "option_expiry": ("Votre option expire demain", "Your option expires tomorrow",
                      "Bonjour,\n\nL'option posée sur {space} le {date} expire demain. Répondez-nous pour la confirmer ; sans nouvelles, l'espace sera libéré.\n\n{org}",
                      "Hello,\n\nYour option on {space} for {date} expires tomorrow. Please reply to confirm it; otherwise the space will be released.\n\n{org}"),
    "quote_unsigned": ("Votre devis pour le {date}", "Your quote for {date}",
                       "Bonjour,\n\nAvez-vous pu consulter notre devis pour votre événement du {date} ? Nous restons à votre disposition pour l'ajuster.\n\n{org}",
                       "Hello,\n\nHave you had a chance to review our quote for your event on {date}? We are happy to adjust it.\n\n{org}"),
    "deposit_unpaid": ("Acompte de votre réservation", "Deposit for your booking",
                       "Bonjour,\n\nMerci pour votre signature. Pour confirmer définitivement votre réservation du {date}, il reste à régler l'acompte : {prep}\n\n{org}",
                       "Hello,\n\nThank you for signing. To confirm your booking on {date}, please pay the deposit: {prep}\n\n{org}"),
    "final_count": ("Nombre définitif de convives", "Final guest count",
                    "Bonjour,\n\nVotre événement du {date} approche : merci de nous indiquer le nombre définitif de convives ainsi que les allergies et régimes particuliers : {prep}\n\n{org}",
                    "Hello,\n\nYour event on {date} is coming up: please confirm the final number of guests and any allergies or dietary needs: {prep}\n\n{org}"),
    "preorder": ("Choix des plats de vos invités", "Your guests' menu choices",
                 "Bonjour,\n\n{missing} invité(s) n'ont pas encore choisi leur plat pour le {date}. Vous pouvez leur renvoyer le lien depuis votre espace : {prep}\n\n{org}",
                 "Hello,\n\n{missing} guest(s) have not chosen their dish yet for {date}. You can resend the link from your space: {prep}\n\n{org}"),
    "balance": ("Solde de votre événement", "Balance for your event",
                "Bonjour,\n\nLe solde de votre événement du {date} arrive à échéance. Vous pouvez le régler depuis votre espace : {prep}\n\n{org}",
                "Hello,\n\nThe balance for your event on {date} is due soon. You can pay it from your space: {prep}\n\n{org}"),
    "after_event": ("Merci pour votre venue", "Thank you for your visit",
                    "Bonjour,\n\nMerci d'avoir choisi {org} pour votre événement. Deux minutes pour nous dire comment s'est passée votre soirée ? {survey}\n\n{org}",
                    "Hello,\n\nThank you for choosing {org} for your event. Could you spare two minutes to tell us how it went? {survey}\n\n{org}"),
}


async def reminders_for_event(org: dict, ev: dict, today=None, dry: bool = False) -> list:
    from datetime import date as _date
    org_id = org["id"]
    block = ev.get("restaurant") or {}
    today = today or _date.today()
    st = await settings(org_id)
    booking = await booking_of(org_id, ev["id"])
    if booking:
        block = {**block, "booking_status": booking["status"], "option_expires_at": booking.get("option_expires_at")}
    quote = await db.quotes.find_one({"org_id": org_id, "event_id": ev["id"], "deleted_at": None}, {"_id": 0}, sort=[("created_at", -1)])
    if quote and not quote.get("sent_at"):
        sent = next((h["at"] for h in quote.get("history") or [] if "nvoy" in (h.get("action", "") + h.get("detail", ""))), None)
        quote = {**quote, "sent_at": sent}
    paid = await paid_total(org_id, ev["id"])
    pre = await db.rs_preorders.count_documents({"org_id": org_id, "event_id": ev["id"]})
    expected = int(block.get("covers_guaranteed") or block.get("covers_estimated") or 0)
    survey = await db.rs_surveys.find_one({"org_id": org_id, "event_id": ev["id"], "submitted_at": {"$ne": None}}, {"_id": 1})
    due = rc.due_reminders(st["reminders"], ev, block, quote, today, paid, max(0, expected - pre), bool(survey))
    out = []
    c = await client_of(org_id, ev)
    l = lang2(c.get("language"))
    for d in due:
        if await db.rs_reminder_logs.find_one({"org_id": org_id, "event_id": ev["id"], "key": d["key"]}, {"_id": 1}):
            continue
        if dry:
            out.append(d)
            continue
        prep = url_for("prep", await make_link(org_id, "prep", ev["id"])) if d["kind"] in ("deposit_unpaid", "final_count", "preorder", "balance") else ""
        survey_url = ""
        if d["kind"] == "after_event":
            survey_url = url_for("survey", await make_link(org_id, "survey", ev["id"]))
            await db.rs_surveys.update_one({"org_id": org_id, "event_id": ev["id"]}, {"$setOnInsert": {"id": new_id(), "org_id": org_id, "event_id": ev["id"], "created_at": now_iso(), "submitted_at": None}}, upsert=True)
        spaces = {s["id"]: s for s in await _all("rs_spaces", org_id)}
        vals = {"date": block.get("date", ""), "org": org.get("name", ""), "prep": prep, "survey": survey_url, "missing": max(0, expected - pre),
                "space": ", ".join(rc.name_of(spaces[s], l) for s in block.get("space_ids") or [] if s in spaces) or "l'espace"}
        tpl = ((st["reminders"].get(d["kind"]) or {}).get("templates") or {}).get(l) or {}
        fr_s, en_s, fr_b, en_b = TEMPLATES[d["kind"]]
        subject = (tpl.get("subject") or (en_s if l == "en" else fr_s)).format(**vals)
        body = (tpl.get("body") or (en_b if l == "en" else fr_b)).format(**vals)
        ok = await mail(org, c.get("email", ""), subject, body)
        await db.rs_reminder_logs.insert_one({"id": new_id(), "org_id": org_id, "event_id": ev["id"], "key": d["key"], "kind": d["kind"], "to": c.get("email", ""),
                                              "subject": subject, "sent": ok, "at": now_iso()})
        out.append({**d, "sent": ok})
    return out


async def expire_options(org: dict) -> int:
    """Options expirées : espace libéré, client prévenu."""
    n = 0
    for b in await _all("rs_bookings", org["id"], {"status": "option", "option_expires_at": {"$lt": now_iso(), "$ne": None}}):
        await db.rs_bookings.update_one({"org_id": org["id"], "id": b["id"]}, {"$set": {"status": "expired", "updated_at": now_iso()}})
        ev = await db.events.find_one({"org_id": org["id"], "id": b.get("event_id")}, {"_id": 0}) or {}
        if ev:
            await db.events.update_one({"org_id": org["id"], "id": ev["id"]}, {"$push": {"history": {"at": now_iso(), "by": "Système", "action": "Option", "detail": "Option expirée : espace libéré"}}})
            c = await client_of(org["id"], ev)
            l = lang2(c.get("language"))
            await mail(org, c.get("email", ""), "Option expired" if l == "en" else "Option expirée",
                       (f"Hello,\n\nYour option for {b['date']} has expired and the space has been released. Contact us if you would like to book again.\n\n{org.get('name', '')}" if l == "en"
                        else f"Bonjour,\n\nVotre option du {b['date']} a expiré et l'espace a été libéré. Contactez-nous si vous souhaitez réserver à nouveau.\n\n{org.get('name', '')}"))
        n += 1
    return n


async def tick() -> None:
    """Appelée par le planificateur, épinglée sur une société."""
    import tenant_router as tenants
    org_id = tenants._org.get()
    org = await org_of(org_id) if org_id else {}
    if not org or not enabled(org):
        return
    await expire_options(org)
    for ev in await db.events.find({"org_id": org["id"], "restaurant": {"$exists": True}, "deleted_at": None}, {"_id": 0}).to_list(2000):
        try:
            await reminders_for_event(org, ev)
        except Exception:
            logger.exception("Relances restaurant en échec (%s)", ev.get("id"))
