"""Module métier Restaurant (orgs.modules contient « restaurant ») : espace interne /api/restaurant/*.

Établissements, espaces et disponibilités ; carte, menus, formules, forfaits, frais ; ingrédients, fiches techniques et coûts ;
événements au restaurant (bloc `restaurant` de l'événement de l'application), devis, fiche de fonction, production,
brigade, annulation, pré-commandes, relances, paiement en ligne (Stripe Connect), IA, tableau de bord.

Droits : rubrique « Événements » (lecture / écriture) ; coûts et prix d'achat masqués sans le droit « coûts »
(middleware existant), prix de vente masqués pour les profils qui les cachent.
"""
from __future__ import annotations

import base64
import io
import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

import restaurant_core as rc
import restaurant_svc as svc
from core import Ctx, audit, db, need, new_id, now_iso
from routes_billing import hist

router = APIRouter(prefix="/api/restaurant")
_R, _W = need("events:read"), need("events:write")


async def _module(ctx: Ctx) -> dict:
    org = await svc.org_of(ctx.org_id)
    if not svc.enabled(org):
        raise HTTPException(403, "Module Restaurant non activé pour cette société")
    return org


async def R(ctx: Ctx = Depends(_R)) -> Ctx:
    await _module(ctx)
    return ctx


async def W(ctx: Ctx = Depends(_W)) -> Ctx:
    await _module(ctx)
    return ctx


def _costs(ctx: Ctx) -> bool:
    return ctx.can("finance:costs")


# ---------------------------------------------------------------------------------------------
# Schémas
# ---------------------------------------------------------------------------------------------
class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class I18n(_M):
    fr: str = Field("", max_length=300)
    en: str = Field("", max_length=300)


class I18nLong(_M):
    fr: str = Field("", max_length=4000)
    en: str = Field("", max_length=4000)


class ServiceCharge(_M):
    mode: Literal["none", "percent", "flat"] = "none"
    value: float = Field(0, ge=0, le=100000)
    taxable: Optional[bool] = None
    label: str = Field("Frais de service", max_length=80)


class Tier(_M):
    days_before: int = Field(ge=0, le=730)
    retain_pct: float = Field(ge=0, le=100)


class Policy(_M):
    tiers: List[Tier] = Field(default_factory=lambda: [Tier(**t) for t in rc.DEFAULT_CANCELLATION["tiers"]], max_length=8)
    late_hours: int = Field(72, ge=0, le=720)
    late_due_pct: float = Field(100, ge=0, le=100)


class EstablishmentIn(_M):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field("", max_length=300)
    city: str = Field("", max_length=120)
    country: Literal["FR", "CA-QC"] = "FR"
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=200)
    opening_hours: str = Field("", max_length=1000)
    closed_weekdays: List[int] = Field([], max_length=7)
    closures: List[str] = Field([], max_length=400)
    default_language: Literal["fr-FR", "en-US"] = "fr-FR"
    service_charge: ServiceCharge = ServiceCharge()
    cancellation_policy: Policy = Policy()
    deposit_pct: float = Field(30, ge=0, le=100)
    guarantee_deadline_days: int = Field(7, ge=0, le=120)
    option_days: int = Field(3, ge=1, le=30)
    google_review_url: str = Field("", max_length=500)
    venue_id: str = Field("", max_length=64)
    logo: str = Field("", max_length=500)
    color: str = Field("#1f2937", max_length=9)


class Capacities(_M):
    seated: int = Field(0, ge=0, le=10000)
    banquet: int = Field(0, ge=0, le=10000)
    standing: int = Field(0, ge=0, le=20000)
    theatre: int = Field(0, ge=0, le=20000)
    u_shape: int = Field(0, ge=0, le=2000)


class Pricing(_M):
    hire_mode: Literal["none", "flat", "hourly"] = "none"
    hire_price: float = Field(0, ge=0)
    min_spend_mode: Literal["none", "amount", "per_cover"] = "none"
    min_spend: float = Field(0, ge=0)
    min_covers: int = Field(0, ge=0)


class SlotRule(Pricing):
    slot: Literal["midi", "soir", "journee", "brunch", "all"] = "all"
    weekdays: List[int] = Field([], max_length=7)


class RoomBlock(_M):
    room_type: str = Field("", max_length=80)
    count: int = Field(0, ge=0)
    nightly_rate: float = Field(0, ge=0)


class SpaceIn(_M):
    establishment_id: str = Field(min_length=1, max_length=64)
    kind: Literal["room", "terrace", "garden", "rooftop", "bar", "whole_venue", "guest_room_block"] = "room"
    name: I18n
    description: I18nLong = I18nLong()
    capacities: Capacities = Capacities()
    area_m2: float = Field(0, ge=0)
    indoor: bool = True
    amenities: List[str] = Field([], max_length=40)
    combinable_with: List[str] = Field([], max_length=20)
    photos: List[str] = Field([], max_length=20)
    pricing: Pricing = Pricing()
    slot_rules: List[SlotRule] = Field([], max_length=30)
    deposit_pct: Optional[float] = Field(None, ge=0, le=100)
    room_block: Optional[RoomBlock] = None
    active: bool = True
    order: int = 0


class DishIn(_M):
    establishment_ids: List[str] = Field([], max_length=50)
    name: I18n
    category: Literal["amuse_bouche", "entree", "plat", "fromage", "dessert", "piece_cocktail", "boisson", "accompagnement", "autre"] = "plat"
    tax_category: Literal["food", "soft_drink", "alcohol"] = "food"
    description: I18nLong = I18nLong()
    allergens: List[str] = Field([], max_length=14)
    diets: List[str] = Field([], max_length=10)
    price: float = Field(0, ge=0)
    prices: Dict[str, float] = {}
    recipe_id: str = Field("", max_length=64)
    photo: str = Field("", max_length=500)
    active: bool = True


class Course(_M):
    name: I18n
    dish_ids: List[str] = Field([], max_length=30)
    choice_count: int = Field(1, ge=1, le=10)


class MenuIn(_M):
    establishment_ids: List[str] = Field([], max_length=50)
    name: I18n
    description: I18nLong = I18nLong()
    courses: List[Course] = Field([], max_length=12)
    price: float = Field(0, ge=0)
    tax_category: Literal["food", "soft_drink", "alcohol"] = "food"
    min_covers: int = Field(0, ge=0)
    kids: bool = False
    active: bool = True


class ExtraIn(_M):
    establishment_ids: List[str] = Field([], max_length=50)
    kind: Literal["beverage", "option"] = "beverage"
    name: I18n
    description: I18nLong = I18nLong()
    unit: Literal["person", "flat", "hour", "bottle"] = "person"
    price: float = Field(0, ge=0)
    tax_category: Literal["food", "soft_drink", "alcohol", "room_hire", "service", "fee"] = "soft_drink"
    active: bool = True


class TaxSplit(_M):
    category: Literal["food", "soft_drink", "alcohol", "room_hire", "service", "fee"]
    pct: float = Field(ge=0, le=100)


class PkgComponent(_M):
    type: Literal["space", "menu", "extra", "text"] = "text"
    ref_id: str = Field("", max_length=64)
    label: str = Field("", max_length=200)


class PackageIn(_M):
    establishment_ids: List[str] = Field([], max_length=50)
    kind: Literal["study_day", "half_study_day", "private_party", "cocktail", "custom"] = "custom"
    name: I18n
    visible_content: I18nLong = I18nLong()
    components: List[PkgComponent] = Field([], max_length=30)
    pricing: Literal["per_person", "flat"] = "per_person"
    price: float = Field(0, ge=0)
    tax_split: List[TaxSplit] = Field(default_factory=lambda: [TaxSplit(category="food", pct=100)], max_length=6)
    includes_space: bool = False
    layout: Literal["seated", "banquet", "standing", "theatre", "u_shape"] = "seated"
    slot: Literal["midi", "soir", "journee", "brunch"] = "soir"
    active: bool = True


class FeeIn(_M):
    establishment_id: str = Field(min_length=1, max_length=64)
    kind: Literal["corkage", "cake", "late_hour", "cloakroom", "cleaning", "other"]
    label: str = Field("", max_length=120)
    unit: Literal["bottle", "person", "hour", "flat"] = "flat"
    amount: float = Field(0, ge=0)
    tax_category: Literal["food", "soft_drink", "alcohol", "room_hire", "service", "fee"] = "fee"
    auto: bool = True


class IngredientIn(_M):
    name: str = Field(min_length=1, max_length=160)
    unit: str = Field("kg", max_length=12)
    purchase_price: float = Field(0, ge=0)
    supplier: str = Field("", max_length=160)
    supplier_id: str = Field("", max_length=64)
    allergens: List[str] = Field([], max_length=14)
    yield_pct: float = Field(100, gt=0, le=100)


class RecipeLine(_M):
    ingredient_id: str = Field("", max_length=64)
    sub_recipe_id: str = Field("", max_length=64)
    qty: float = Field(0, ge=0)
    unit: str = Field("", max_length=12)


class RecipeIn(_M):
    name: str = Field(min_length=1, max_length=160)
    dish_id: str = Field("", max_length=64)
    is_sub_recipe: bool = False
    portions: float = Field(1, gt=0, le=10000)
    lines: List[RecipeLine] = Field([], max_length=80)
    steps: str = Field("", max_length=8000)
    prep_minutes: int = Field(0, ge=0)
    photo: str = Field("", max_length=500)


class FormIn(_M):
    establishment_id: str = Field(min_length=1, max_length=64)
    name: str = Field("Demande d'événement", max_length=120)
    fields: List[str] = Field(default_factory=lambda: ["event_type", "date", "alt_date", "slot", "guests", "budget", "space", "package", "menu", "beverages", "diets", "message", "company"], max_length=30)
    required: List[str] = Field(default_factory=lambda: ["date", "guests"], max_length=30)
    intro: I18nLong = I18nLong()
    show_prices: bool = True
    estimate_note: I18n = I18n(fr="Estimation indicative, devis définitif sous 24 h.", en="Indicative estimate, final quote within 24 hours.")
    online_option: bool = False
    option_days: int = Field(3, ge=1, le=14)
    max_options_per_day: int = Field(3, ge=1, le=50)
    languages: List[Literal["fr", "en"]] = ["fr", "en"]
    active: bool = True


class PartnerIn(_M):
    """Prestataire sélectionné par le restaurant (fiche du module Prestataires) : recommandé aux clients, rattachable aux événements."""
    provider_id: str = Field(min_length=1, max_length=64)
    establishment_ids: List[str] = Field([], max_length=50)  # vide : tous les établissements
    description: I18nLong = I18nLong()  # texte montré au client
    conditions: str = Field("", max_length=2000)  # interne : commission, accès, horaires de livraison…
    commission_percent: float = Field(0, ge=0, le=100)
    show_public: bool = True
    active: bool = True
    order: int = Field(0, ge=0, le=9999)


MODELS = {"establishments": EstablishmentIn, "spaces": SpaceIn, "dishes": DishIn, "menus": MenuIn, "extras": ExtraIn, "packages": PackageIn,
          "fees": FeeIn, "ingredients": IngredientIn, "recipes": RecipeIn, "forms": FormIn, "partners": PartnerIn}
SORT = {"establishments": [("name", 1)], "spaces": [("order", 1), ("created_at", 1)], "dishes": [("category", 1), ("name.fr", 1)], "ingredients": [("name", 1)],
        "recipes": [("name", 1)], "partners": [("order", 1), ("created_at", 1)]}


# ---------------------------------------------------------------------------------------------
# Référentiels et réglages
# ---------------------------------------------------------------------------------------------
@router.get("/meta")
async def meta(ctx: Ctx = Depends(R)):
    return {"allergens": [{"key": k, "fr": f, "en": e} for k, f, e in rc.ALLERGENS], "diets": [{"key": k, "label": l} for k, l in rc.DIETS],
            "dish_categories": rc.DISH_CATEGORIES, "space_kinds": rc.SPACE_KINDS, "layouts": rc.LAYOUT_LABELS, "slots": rc.SLOT_TIMES, "event_types": rc.EVENT_TYPES,
            "tax_profiles": {k: {"label": v["label"], "currency": v["currency"], "rates": v["rates"], "components": v["components"]} for k, v in rc.TAX_PROFILES.items()},
            "fee_kinds": rc.FEE_LABELS, "staff_roles": rc.STAFF_LABELS, "reminder_kinds": {k: {"label": v[0], "offsets": v[1]} for k, v in rc.REMINDER_KINDS.items()},
            "default_ratios": rc.DEFAULT_RATIOS, "default_cancellation": rc.DEFAULT_CANCELLATION, "can_see_costs": _costs(ctx), "stripe_configured": svc.stripe_ready()}


class SettingsIn(_M):
    tax_overrides: Dict[str, Dict[str, Dict[str, float]]] = {}
    ratios: Dict[str, Dict[str, float]] = {}
    reminders: Dict[str, dict] = {}
    hourly_costs: Dict[str, float] = {}
    food_cost_alert: float = Field(30, ge=1, le=100)


@router.get("/settings")
async def get_settings(ctx: Ctx = Depends(R)):
    return await svc.settings(ctx.org_id)


@router.put("/settings")
async def put_settings(body: SettingsIn, ctx: Ctx = Depends(W)):
    if not ctx.can("org:write"):
        raise HTTPException(403, "Réservé aux administrateurs de la société")
    data = body.model_dump()
    data["reminders"] = {k: {"enabled": bool(v.get("enabled", True)), "offsets": [int(x) for x in (v.get("offsets") or rc.REMINDER_KINDS[k][1])][:4],
                             "templates": v.get("templates") or {}} for k, v in data["reminders"].items() if k in rc.REMINDER_KINDS}
    data["ratios"] = {k: {r: float(n) for r, n in v.items() if r in rc.STAFF_ROLES} for k, v in (data["ratios"] or rc.DEFAULT_RATIOS).items() if k in rc.DEFAULT_RATIOS}
    await db.rs_settings.update_one({"org_id": ctx.org_id, "id": "settings"}, {"$set": {**data, "updated_at": now_iso()}}, upsert=True)
    await audit(ctx.org_id, ctx.member, "restaurant_settings", "Réglages du module Restaurant")
    return await svc.settings(ctx.org_id)


# ---------------------------------------------------------------------------------------------
# Catalogue générique (établissements, espaces, plats, menus, forfaits, formules, frais, ingrédients, fiches, formulaires)
# ---------------------------------------------------------------------------------------------
async def _validate(ctx: Ctx, kind: str, d: dict, iid: str = "") -> dict:
    if kind in ("dishes", "ingredients"):
        d["allergens"] = [a for a in d.get("allergens") or [] if a in rc.ALLERGEN_KEYS]
    if kind == "dishes":
        d["diets"] = [x for x in d.get("diets") or [] if x in rc.DIET_KEYS]
    if kind in ("spaces", "fees", "forms"):
        await ctx.get("rs_establishments", d["establishment_id"])
    if kind == "partners":
        await ctx.get("provider_profiles", d["provider_id"])
        for eid in d.get("establishment_ids") or []:
            await ctx.get("rs_establishments", eid)
        if await db.rs_partners.find_one(ctx.q({"provider_id": d["provider_id"], "id": {"$ne": iid}}), {"_id": 1}):
            raise HTTPException(409, "Ce prestataire est déjà dans votre sélection")
    if kind == "packages":
        tot = sum(t["pct"] for t in d.get("tax_split") or [])
        if abs(tot - 100) > 0.01:
            raise HTTPException(400, "La répartition fiscale de la formule doit totaliser 100 %")
    if kind == "recipes":
        for l in d.get("lines") or []:
            if not (l.get("ingredient_id") or l.get("sub_recipe_id")):
                raise HTTPException(400, "Chaque ligne de fiche technique doit viser un ingrédient ou une sous-recette")
    return d


async def _after(ctx: Ctx, kind: str, doc: dict) -> None:
    if kind == "recipes" and doc.get("dish_id"):
        await db.rs_dishes.update_one(ctx.q({"id": doc["dish_id"]}), {"$set": {"recipe_id": doc["id"]}})
    if kind == "forms":
        if not await db.rs_links.find_one({"org_id": ctx.org_id, "kind": "form", "ref_id": doc["id"], "revoked": False}, {"_id": 1}):
            await svc.make_link(ctx.org_id, "form", doc["id"])
    if kind == "establishments":
        st = await db.rs_fees.count_documents(ctx.q({"establishment_id": doc["id"]}))
        if not st:  # frais types, désactivés tant que le restaurant ne les a pas chiffrés
            for k, unit in (("corkage", "bottle"), ("cake", "person"), ("late_hour", "hour"), ("cloakroom", "flat")):
                await ctx.insert("rs_fees", {"establishment_id": doc["id"], "kind": k, "label": rc.FEE_LABELS[k], "unit": unit, "amount": 0, "tax_category": "fee", "auto": True})


def _decorate(kind: str, rows: list, ctx: Ctx, w: dict | None = None) -> list:
    if kind == "menus" and w:
        for m in rows:
            m.update({f"derived_{k}": v for k, v in rc.menu_derived(m, w["dishes"]).items()})
    return rows


@router.get("/catalog/{kind}")
async def list_items(kind: Literal["establishments", "spaces", "dishes", "menus", "extras", "packages", "fees", "ingredients", "recipes", "forms", "partners"], ctx: Ctx = Depends(R)):
    rows = await ctx.list(svc.CATALOG[kind], sort=SORT.get(kind, [("created_at", 1)]))
    w = {"dishes": {d["id"]: d for d in await ctx.list("rs_dishes")}} if kind == "menus" else None
    if kind == "recipes" or kind == "dishes":
        ings = {i["id"]: i for i in await ctx.list("rs_ingredients")}
        recs = {r["id"]: r for r in await ctx.list("rs_recipes")} if kind == "dishes" else {r["id"]: r for r in rows}
        for r in rows:
            rec = r if kind == "recipes" else recs.get(r.get("recipe_id") or "")
            if not rec:
                continue
            try:
                c = rc.recipe_cost(rec, ings, recs)
            except rc.CostError as exc:
                r["cost_error"] = str(exc)
                continue
            r["derived_allergens"] = c["allergens"]
            r["unit_cost"] = c["per_portion"]
            r["cost_total"] = c["total"] if kind == "recipes" else None
            if kind == "dishes" and r.get("price"):
                r["margin_percent"] = rc.ratio(c["per_portion"], r["price"])
    if kind == "partners":
        await svc.decorate_partners(ctx.org_id, rows, contact=True)
    if kind == "forms":
        for f in rows:
            f["has_link"] = bool(await db.rs_links.find_one({"org_id": ctx.org_id, "kind": "form", "ref_id": f["id"], "revoked": False}, {"_id": 1}))
    return _decorate(kind, rows, ctx, w)


@router.post("/catalog/{kind}", status_code=201)
async def create_item(kind: Literal["establishments", "spaces", "dishes", "menus", "extras", "packages", "fees", "ingredients", "recipes", "forms", "partners"], request: Request, ctx: Ctx = Depends(W)):
    body = MODELS[kind](**(await request.json()))
    d = await _validate(ctx, kind, body.model_dump())
    doc = await ctx.insert(svc.CATALOG[kind], d)
    await _after(ctx, kind, doc)
    return doc


@router.put("/catalog/{kind}/{iid}")
async def update_item(kind: Literal["establishments", "spaces", "dishes", "menus", "extras", "packages", "fees", "ingredients", "recipes", "forms", "partners"], iid: str, request: Request, ctx: Ctx = Depends(W)):
    body = MODELS[kind](**(await request.json()))
    d = await _validate(ctx, kind, body.model_dump(), iid)
    if kind == "ingredients":
        old = await ctx.get("rs_ingredients", iid)
        if old.get("purchase_price") != d["purchase_price"]:
            await db.rs_ingredients.update_one(ctx.q({"id": iid}), {"$push": {"cost_history": {"$each": [{"at": now_iso(), "purchase_price": old.get("purchase_price")}], "$slice": -50}}})
    doc = await ctx.update(svc.CATALOG[kind], iid, d)
    await _after(ctx, kind, doc)
    return doc


@router.delete("/catalog/{kind}/{iid}")
async def delete_item(kind: Literal["establishments", "spaces", "dishes", "menus", "extras", "packages", "fees", "ingredients", "recipes", "forms", "partners"], iid: str, ctx: Ctx = Depends(W)):
    if kind == "establishments" and await db.rs_spaces.count_documents(ctx.q({"establishment_id": iid})):
        raise HTTPException(409, "Supprimez d'abord les espaces de cet établissement")
    if kind == "spaces" and await db.rs_bookings.count_documents(ctx.q({"space_ids": iid, "status": {"$in": ["option", "confirmed"]}, "date": {"$gte": now_iso()[:10]}})):
        raise HTTPException(409, "Cet espace a des réservations à venir")
    await ctx.delete(svc.CATALOG[kind], iid)
    if kind == "forms":
        await db.rs_links.update_many(ctx.q({"kind": "form", "ref_id": iid}), {"$set": {"revoked": True}})
    return {"ok": True}


@router.post("/forms/{fid}/link")
async def form_link(fid: str, ctx: Ctx = Depends(W)):
    """Nouveau lien public du formulaire (l'ancien cesse de fonctionner). Renvoie l'URL, le code iframe et l'URL du QR code."""
    await ctx.get("rs_forms", fid)
    token = await svc.make_link(ctx.org_id, "form", fid)
    url = svc.url_for("form", token)
    return {"url": url, "iframe": f'<iframe src="{url}?embed=1" style="width:100%;min-height:900px;border:0" title="Demande d\'événement"></iframe>',
            "turnstile_site_key": os.environ.get("TURNSTILE_SITE_KEY", "")}


# ---------------------------------------------------------------------------------------------
# Disponibilités et calendrier
# ---------------------------------------------------------------------------------------------
class AvailIn(_M):
    establishment_id: str
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot: Literal["midi", "soir", "journee", "brunch"] = "soir"
    start: str = ""
    end: str = ""
    covers: int = Field(0, ge=0)
    layout: Literal["seated", "banquet", "standing", "theatre", "u_shape"] = "seated"


async def availability(org_id: str, body: AvailIn, exclude_event: str | None = None) -> list:
    est = await db.rs_establishments.find_one({"org_id": org_id, "id": body.establishment_id}, {"_id": 0})
    if not est:
        raise HTTPException(404, "Établissement introuvable")
    spaces = [s for s in await svc._all("rs_spaces", org_id, {"establishment_id": body.establishment_id}) if s.get("active", True) and s.get("kind") != "guest_room_block"]
    is_closed = rc.closed(est, body.date)
    out = []
    for s in sorted(spaces, key=lambda x: x.get("order", 0)):
        conf = await svc.check_conflicts(org_id, {"space_ids": [s["id"]], "date": body.date, "slot": body.slot, "start": body.start, "end": body.end}, exclude_event)
        cap = rc.capacity(s, body.layout)
        out.append({"space": s, "free": not conf and not is_closed, "closed": is_closed, "conflicts": [{"event_id": c.get("event_id"), "status": c["status"]} for c in conf],
                    "capacity": cap, "fits": not body.covers or cap >= body.covers})
    # Combinaisons d'espaces libres qui ensemble atteignent la capacité demandée
    combos = []
    by_id = {o["space"]["id"]: o for o in out}
    for o in out:
        for other in o["space"].get("combinable_with") or []:
            p = by_id.get(other)
            if p and o["space"]["id"] < other and o["free"] and p["free"]:
                cap = o["capacity"] + p["capacity"]
                combos.append({"space_ids": [o["space"]["id"], other], "name": f"{rc.name_of(o['space'])} + {rc.name_of(p['space'])}", "capacity": cap, "fits": not body.covers or cap >= body.covers})
    return out + [{"combo": c} for c in combos]


@router.post("/availability")
async def post_availability(body: AvailIn, ctx: Ctx = Depends(R)):
    return await availability(ctx.org_id, body)


@router.get("/calendar")
async def calendar(start: str = "", end: str = "", establishment_id: str = "", ctx: Ctx = Depends(R)):
    start = start or now_iso()[:10]
    end = end or rc.plus_days(start, 31)
    f = {"date": {"$gte": start, "$lte": end}, "status": {"$in": ["option", "confirmed", "blocked"]}}
    if establishment_id:
        f["establishment_id"] = establishment_id
    rows = await ctx.list("rs_bookings", f, sort=[("date", 1), ("start", 1)])
    evs = {e["id"]: e for e in await ctx.list("events", {"id": {"$in": [r.get("event_id") for r in rows if r.get("event_id")]}})}
    for r in rows:
        e = evs.get(r.get("event_id") or "")
        r["event_title"] = (e or {}).get("title", r.get("note", ""))
        r["covers"] = ((e or {}).get("restaurant") or {}).get("covers_guaranteed") or ((e or {}).get("restaurant") or {}).get("covers_estimated")
    return rows


class BlockIn(_M):
    establishment_id: str
    space_ids: List[str] = Field(min_length=1, max_length=20)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: str = Field("00:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field("23:59", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    note: str = Field("", max_length=200)


@router.post("/bookings/block", status_code=201)
async def block_space(body: BlockIn, ctx: Ctx = Depends(W)):
    conf = await svc.check_conflicts(ctx.org_id, body.model_dump())
    if conf:
        raise HTTPException(409, "Espace déjà réservé sur ce créneau")
    return await ctx.insert("rs_bookings", {**body.model_dump(), "status": "blocked", "event_id": None, "source": "internal"})


@router.delete("/bookings/{bid}")
async def unblock(bid: str, ctx: Ctx = Depends(W)):
    b = await ctx.get("rs_bookings", bid)
    if b.get("event_id"):
        raise HTTPException(400, "Réservation liée à un événement : modifiez l'événement")
    await ctx.delete("rs_bookings", bid)
    return {"ok": True}


# ---------------------------------------------------------------------------------------------
# Événements au restaurant
# ---------------------------------------------------------------------------------------------
class QtyRef(_M):
    menu_id: str = ""
    extra_id: str = ""
    qty: float = Field(0, ge=0)


class Allergy(_M):
    label: str = Field(min_length=1, max_length=160)
    count: int = Field(1, ge=1, le=10000)
    table: str = Field("", max_length=40)
    allergens: List[str] = Field([], max_length=14)


class Diet(_M):
    label: str = Field(min_length=1, max_length=80)
    count: int = Field(1, ge=1, le=10000)


class Assign(_M):
    role: str
    member_ids: List[str] = Field([], max_length=50)
    count: int = Field(0, ge=0, le=500)
    hours: float = Field(0, ge=0, le=48)


class EventPartner(_M):
    partner_id: str = Field(min_length=1, max_length=64)
    arrival: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    status: Literal["propose", "choisi_client", "confirme", "annule"] = "propose"
    note: str = Field("", max_length=500)


class RBlock(_M):
    establishment_id: str = Field(min_length=1)
    space_ids: List[str] = Field([], max_length=20)
    layout: Literal["seated", "banquet", "standing", "theatre", "u_shape"] = "seated"
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot: Literal["midi", "soir", "journee", "brunch"] = "soir"
    start: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    service_time: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    end: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    event_type: str = Field("Autre", max_length=60)
    package_id: str = Field("", max_length=64)
    covers_estimated: int = Field(0, ge=0, le=20000)
    covers_guaranteed: int = Field(0, ge=0, le=20000)
    guarantee_deadline: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    menus: List[QtyRef] = Field([], max_length=10)
    extras: List[QtyRef] = Field([], max_length=30)
    corkage_bottles: int = Field(0, ge=0, le=2000)
    cake_brought: bool = False
    late_hours: float = Field(0, ge=0, le=12)
    cloakroom: bool = False
    hours: float = Field(0, ge=0, le=48)
    diets: List[Diet] = Field([], max_length=40)
    allergies: List[Allergy] = Field([], max_length=200)
    preorder_enabled: bool = False
    notes: str = Field("", max_length=4000)
    kitchen_notes: str = Field("", max_length=4000)
    contact_onsite: str = Field("", max_length=200)
    providers_notes: str = Field("", max_length=4000)
    partners: List[EventPartner] = Field([], max_length=30)
    staff: List[Assign] = Field([], max_length=20)
    cancellation_policy: Optional[Policy] = None


class ClientIn(_M):
    first_name: str = Field("", max_length=80)
    last_name: str = Field("", max_length=80)
    company: str = Field("", max_length=120)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=40)
    language: str = "fr-FR"


class NewEventIn(_M):
    title: str = Field("", max_length=200)
    client_id: str = Field("", max_length=64)
    client: Optional[ClientIn] = None
    block: RBlock
    force: bool = False
    source: str = Field("internal", max_length=30)


async def _ensure_contact(ctx: Ctx, cid: str, c: ClientIn | None, source: str) -> str:
    if cid:
        await ctx.get("contacts", cid)
        return cid
    if not c or not (c.first_name or c.last_name or c.company or c.email):
        return ""
    if c.email:
        dup = await db.contacts.find_one(ctx.q({"email": c.email.strip().lower()}), {"_id": 0, "id": 1})
        if dup:
            return dup["id"]
    if c.phone:
        dup = await db.contacts.find_one(ctx.q({"phone": c.phone.strip()}), {"_id": 0, "id": 1})
        if dup:
            return dup["id"]
    from routes_main import ContactIn, _contact
    data = _contact(ContactIn(**{**c.model_dump(), "email": c.email.strip().lower()}, kind="entreprise" if c.company and not c.last_name else "particulier", types=["client"], source=source))
    return (await ctx.insert("contacts", {**data, "interactions": []}))["id"]


async def _check_block(ctx: Ctx, b: dict, exclude_event: str | None, force: bool) -> list:
    await ctx.get("rs_establishments", b["establishment_id"])
    spaces = {s["id"]: s for s in await ctx.list("rs_spaces")}
    if any(s not in spaces for s in b["space_ids"]):
        raise HTTPException(404, "Espace introuvable")
    for k, coll, key in (("menus", "rs_menus", "menu_id"), ("extras", "rs_extras", "extra_id")):
        ids = {x["id"] for x in await ctx.list(coll)}
        if any(m.get(key) not in ids for m in b.get(k) or []):
            raise HTTPException(404, "Menu ou forfait introuvable")
    if b.get("package_id"):
        await ctx.get("rs_packages", b["package_id"])
    for a in b.get("allergies") or []:
        a["allergens"] = [x for x in a.get("allergens") or [] if x in rc.ALLERGEN_KEYS] or sorted(rc.allergens_in(a["label"]))
    conf = await svc.check_conflicts(ctx.org_id, b, exclude_event)
    if conf and not force:
        raise HTTPException(409, {"code": "space_conflict", "message": "Espace déjà réservé (option ou confirmé) sur ce créneau", "conflicts": [{"event_id": c.get("event_id"), "status": c["status"], "date": c["date"]} for c in conf]})
    return conf


def _guarantee(b: dict, est: dict) -> None:
    if not b.get("guarantee_deadline"):
        b["guarantee_deadline"] = rc.plus_days(b["date"], -int(est.get("guarantee_deadline_days") or 7))


def _event_times(b: dict) -> tuple:
    s, e = svc.times_of(b)
    start = f"{b['date']}T{s}"
    end_day = rc.plus_days(b["date"], 1) if rc._minutes(e) <= rc._minutes(s) else b["date"]
    return start, f"{end_day}T{e}"


async def create_restaurant_event(ctx: Ctx, body: NewEventIn, booking_status: str = "option") -> dict:
    b = body.block.model_dump()
    await _check_block(ctx, b, None, body.force)
    est = await ctx.get("rs_establishments", b["establishment_id"])
    _guarantee(b, est)
    cid = await _ensure_contact(ctx, body.client_id, body.client, "Restaurant" if body.source == "internal" else "Formulaire en ligne")
    c = await db.contacts.find_one(ctx.q({"id": cid}), {"_id": 0}) if cid else None
    from routes_main import contact_name
    from routes_ops import EventIn, create_event
    start, end = _event_times(b)
    title = body.title or " ".join(filter(None, [b["event_type"], contact_name(c) if c else ""])) + f" — {est['name']}"
    r = await create_event(EventIn(title=title[:200], type=b["event_type"] if b["event_type"] in ("Mariage", "Séminaire", "Anniversaire", "Soirée privée") else "Autre",
                                   client_id=cid, client_contact_ids=[cid] if cid else [], signatory_contact_id=cid or None, venue_id=est.get("venue_id") or "",
                                   start=start, end=end, guests=b.get("covers_guaranteed") or b.get("covers_estimated") or 0, language=(c or {}).get("language") or est.get("default_language")), ctx)
    await db.events.update_one(ctx.q({"id": r["id"]}), {"$set": {"restaurant": {**b, "source": body.source}, "updated_at": now_iso()}})
    await svc.sync_booking(ctx.org_id, r["id"], b, status=booking_status, source=body.source)
    return await ctx.get("events", r["id"])


@router.post("/events", status_code=201)
async def new_event(body: NewEventIn, ctx: Ctx = Depends(W)):
    ev = await create_restaurant_event(ctx, body)
    return {"id": ev["id"], "code": ev.get("code")}


@router.get("/events")
async def list_events(status: str = "", upcoming: bool = False, ctx: Ctx = Depends(R)):
    f: dict = {"restaurant": {"$exists": True}, **ctx.event_scope()}
    if status:
        f["status"] = status
    if upcoming:
        f["restaurant.date"] = {"$gte": now_iso()[:10]}
    rows = await ctx.list("events", f, sort=[("restaurant.date", 1)])
    bks = {b["event_id"]: b for b in await ctx.list("rs_bookings", {"event_id": {"$in": [e["id"] for e in rows]}, "status": {"$in": ["option", "confirmed"]}})}
    ests = {e["id"]: e for e in await ctx.list("rs_establishments")}
    spaces = {s["id"]: s for s in await ctx.list("rs_spaces")}
    out = []
    for e in rows:
        b = e["restaurant"]
        bk = bks.get(e["id"])
        out.append({"id": e["id"], "code": e.get("code"), "title": e["title"], "status": e["status"], "date": b.get("date"), "slot": b.get("slot"), "event_type": b.get("event_type"),
                    "establishment": (ests.get(b.get("establishment_id")) or {}).get("name", ""), "spaces": [rc.name_of(spaces[s]) for s in b.get("space_ids") or [] if s in spaces],
                    "covers": b.get("covers_guaranteed") or b.get("covers_estimated") or 0, "covers_guaranteed": bool(b.get("covers_guaranteed")),
                    "booking": {"status": bk["status"], "option_expires_at": bk.get("option_expires_at")} if bk else None, "source": b.get("source")})
    return out


async def _ev(ctx: Ctx, eid: str) -> dict:
    ev = await ctx.get("events", eid, ctx.event_scope())
    if "restaurant" not in ev:
        raise HTTPException(404, "Cet événement n'a pas de bloc Restaurant")
    return ev


async def _detail(ctx: Ctx, ev: dict) -> dict:
    b = ev["restaurant"]
    c = await svc.client_of(ctx.org_id, ev)
    lang = svc.lang2(c.get("language") or ev.get("language"))
    comp = await svc.compute(ctx.org_id, b, lang)
    w = comp["world"]
    pre = await ctx.list("rs_preorders", {"event_id": ev["id"]}, sort=[("table", 1), ("guest_name", 1)])
    st = await svc.settings(ctx.org_id)
    covers = b.get("covers_guaranteed") or b.get("covers_estimated") or 0
    needs = rc.staff_needs(covers, b.get("layout") or "seated", st["ratios"])
    team = {t["id"]: t for t in await ctx.list("team")}
    staff_cost = 0.0
    for a in b.get("staff") or []:
        rate = float(st["hourly_costs"].get(a["role"]) or 0)
        for mid in a.get("member_ids") or []:
            t = team.get(mid) or {}
            staff_cost += float(t.get("hourly_cost") or rate) * float(a.get("hours") or 0)
        staff_cost += rate * float(a.get("hours") or 0) * max(0, int(a.get("count") or 0) - len(a.get("member_ids") or []))
    recipes = {r["id"]: r for r in await ctx.list("rs_recipes")}
    ings = {i["id"]: i for i in await ctx.list("rs_ingredients")}
    counts = rc.dish_counts({**b, "covers": covers}, w["menus"], pre)
    prod = rc.production(counts, w["dishes"], recipes, ings)
    quotes = await ctx.list("quotes", {"event_id": ev["id"]}, sort=[("created_at", -1)])
    paid = await svc.paid_total(ctx.org_id, ev["id"])
    links = {k: bool(await db.rs_links.find_one(ctx.q({"kind": k, "ref_id": ev["id"], "revoked": False}), {"_id": 1})) for k in ("prep", "guests", "survey")}
    sheets = await ctx.list("rs_function_sheets", {"event_id": ev["id"]}, sort=[("version", -1)], limit=1)
    survey = await db.rs_surveys.find_one(ctx.q({"event_id": ev["id"]}), {"_id": 0})
    profitability = None
    if _costs(ctx):
        rev = comp["calc"]["total_ht"]
        cost = prod["total_cost"] + staff_cost
        profitability = {"revenue_ht": rev, "cost_ht": rc.r2(cost), "food_cost": prod["total_cost"], "staff_cost": rc.r2(staff_cost), "margin_ht": rc.r2(rev - cost),
                         "margin_percent": round((rev - cost) / rev * 100, 1) if rev else None}
    return {"event": ev, "block": b, "client": c, "calc": comp["calc"], "tax_profile": {"key": comp["profile"]["key"], "label": comp["profile"]["label"]},
            "booking": await svc.booking_of(ctx.org_id, ev["id"]), "establishment": w["establishment"],
            "alerts": rc.allergy_alerts(b, w["menus"], w["dishes"], pre), "staff_needs": needs, "preorders": {"count": len(pre), "expected": covers, "rows": pre},
            "dish_counts": [{"dish_id": k, "name": rc.name_of(w["dishes"][k]) if k in w["dishes"] else k, "count": v} for k, v in counts.items()],
            "quotes": [{"id": q["id"], "number": q["number"], "status": q["status"], "total_ttc": q.get("total_ttc"), "created_at": q["created_at"]} for q in quotes],
            "paid": paid, "links": links, "function_sheet": sheets[0] if sheets else None, "survey": survey, "profitability": profitability,
            "cancellation_policy": b.get("cancellation_policy") or w["establishment"].get("cancellation_policy") or rc.DEFAULT_CANCELLATION,
            "reminders": await ctx.list("rs_reminder_logs", {"event_id": ev["id"]}, sort=[("at", -1)], limit=50)}


@router.get("/events/{eid}")
async def get_event(eid: str, ctx: Ctx = Depends(R)):
    return await _detail(ctx, await _ev(ctx, eid))


async def _mark_sheet_changed(ctx: Ctx, eid: str) -> None:
    last = await ctx.list("rs_function_sheets", {"event_id": eid}, sort=[("version", -1)], limit=1)
    if last and last[0].get("sent_at") and not last[0].get("changed_since_sent"):
        await db.rs_function_sheets.update_one(ctx.q({"id": last[0]["id"]}), {"$set": {"changed_since_sent": True}})
        await _notify_staff(ctx, eid, "Fiche de fonction modifiée après envoi")


async def _notify_staff(ctx: Ctx, eid: str, text: str) -> None:
    await db.notifications.insert_one({"id": new_id(), "org_id": ctx.org_id, "type": "restaurant", "event_id": eid, "text": text, "read": False, "created_at": now_iso()})


PRESERVE = ("notes_client", "providers_client", "print_title", "requested_space_ids", "online_option")


async def save_block(ctx: Ctx, ev: dict, b: dict, force: bool = False) -> dict:
    await _check_block(ctx, b, ev["id"], force)
    est = await ctx.get("rs_establishments", b["establishment_id"])
    _guarantee(b, est)
    for k in PRESERVE:  # champs saisis par le client ou le formulaire, absents du schéma interne
        if k not in b and k in ev["restaurant"]:
            b[k] = ev["restaurant"][k]
    b["source"] = ev["restaurant"].get("source", "internal")
    start, end = _event_times(b)
    await db.events.update_one(ctx.q({"id": ev["id"]}), {"$set": {"restaurant": b, "start": start, "end": end, "guests": b.get("covers_guaranteed") or b.get("covers_estimated") or 0, "updated_at": now_iso()},
                                                         "$push": {"history": {"$each": [hist(ctx, "Restaurant", "Bloc Restaurant modifié")], "$slice": -300}}})
    await svc.sync_booking(ctx.org_id, ev["id"], b)
    await _mark_sheet_changed(ctx, ev["id"])
    return await ctx.get("events", ev["id"])


@router.put("/events/{eid}/block")
async def put_block(eid: str, body: RBlock, force: bool = False, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    await save_block(ctx, ev, body.model_dump(), force)
    return await _detail(ctx, await _ev(ctx, eid))


@router.post("/events/{eid}/confirm")
async def confirm(eid: str, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    b = ev["restaurant"]
    if await svc.check_conflicts(ctx.org_id, b, eid):
        raise HTTPException(409, "Espace déjà réservé sur ce créneau : impossible de confirmer")
    await svc.sync_booking(ctx.org_id, eid, b, status="confirmed")
    if ev["status"] in ("demande", "devis_envoye"):
        await db.events.update_one(ctx.q({"id": eid}), {"$set": {"status": "confirme", "updated_at": now_iso()}, "$push": {"history": hist(ctx, "Statut", "Confirmé (réservation d'espace)")}})
    return await _detail(ctx, await _ev(ctx, eid))


@router.post("/events/{eid}/release")
async def release(eid: str, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    await svc.sync_booking(ctx.org_id, eid, {**ev["restaurant"], "space_ids": []})
    return {"ok": True}


@router.get("/events/{eid}/estimate")
async def event_estimate(eid: str, ctx: Ctx = Depends(R)):
    ev = await _ev(ctx, eid)
    return (await svc.compute(ctx.org_id, ev["restaurant"]))["calc"]


@router.post("/estimate")
async def preview_estimate(body: RBlock, ctx: Ctx = Depends(R)):
    return (await svc.compute(ctx.org_id, body.model_dump()))["calc"]


# --- Devis ---------------------------------------------------------------------------------
def quote_lines(calc: dict) -> list:
    unit = {"pers.": "pers.", "heure": "h", "forfait": "forfait", "bottle": "bouteille", "person": "pers.", "hour": "h", "flat": "forfait"}
    return [{"label": l["label"][:300], "description": (l.get("description") or "")[:600], "qty": l["qty"], "unit_price": l["unit_price"], "vat": l["vat"], "kind": "service",
             "unit": unit.get(l.get("unit") or "", "")} for l in calc["lines"] if l["qty"] > 0]


@router.post("/events/{eid}/quote")
async def make_quote(eid: str, ctx: Ctx = Depends(W)):
    """Devis généré depuis le bloc Restaurant (constructeur de devis existant). Un devis en brouillon est mis à jour ; sinon une nouvelle version est créée."""
    ev = await _ev(ctx, eid)
    c = await svc.client_of(ctx.org_id, ev)
    comp = await svc.compute(ctx.org_id, ev["restaurant"], svc.lang2(c.get("language")))
    calc, est = comp["calc"], comp["world"]["establishment"]
    lines = quote_lines(calc)
    if not lines:
        raise HTTPException(400, "Rien à facturer : choisissez au moins un espace, une formule ou un menu")
    pol = ev["restaurant"].get("cancellation_policy") or est.get("cancellation_policy") or rc.DEFAULT_CANCELLATION
    notes = "\n".join(filter(None, [f"Conditions d'annulation : {rc.policy_text(pol, svc.lang2(c.get('language')))}",
                                    f"Nombre définitif de convives à confirmer avant le {ev['restaurant'].get('guarantee_deadline')}. Facturation sur la base du nombre garanti (ou du nombre réel s'il est supérieur).",
                                    f"Frais de service non taxés : {calc['service_charge_untaxed']:.2f}" if calc["service_charge_untaxed"] else "",
                                    comp["profile"].get("legal_mentions", "")]))
    from routes_billing import totals
    draft = await db.quotes.find_one(ctx.q({"event_id": eid, "status": "brouillon"}), {"_id": 0}, sort=[("created_at", -1)])
    if draft:
        await db.quotes.update_one(ctx.q({"id": draft["id"]}), {"$set": {"lines": lines, "notes": notes, "deposit_percent": float(est.get("deposit_pct") or 30), **totals(lines), "updated_at": now_iso()},
                                                               "$push": {"history": hist(ctx, "Restaurant", "Lignes recalculées depuis le bloc Restaurant")}})
        q = await ctx.get("quotes", draft["id"])
    else:
        from routes_quotes import DirectIn, direct_quote
        q = await direct_quote(ctx, DirectIn(event_id=eid, lines=lines, deposit_percent=min(99, float(est.get("deposit_pct") or 30)), notes=notes[:2000], language=c.get("language") or ""))
    await db.quotes.update_one(ctx.q({"id": q["id"]}), {"$set": {"restaurant": {"currency": calc["currency"], "taxes": calc["taxes"], "service_charge_untaxed": calc["service_charge_untaxed"]}}})
    await _mark_sheet_changed(ctx, eid)
    return await ctx.get("quotes", q["id"])


# --- Fiche de fonction (BEO) ----------------------------------------------------------------
async def sheet_content(ctx: Ctx, ev: dict) -> dict:
    d = await _detail(ctx, ev)
    b, w = d["block"], await svc.world(ctx.org_id, d["block"].get("establishment_id"))
    spaces = {s["id"]: s for s in w["spaces"]}
    menus = []
    for m in b.get("menus") or []:
        menu = w["menus"].get(m.get("menu_id"))
        if menu:
            menus.append({"name": rc.name_of(menu), "qty": m.get("qty") or d["preorders"]["expected"], "courses": [
                {"name": rc.name_of(c) if isinstance(c.get("name"), dict) else c.get("name", ""), "dishes": [{"name": rc.name_of(w["dishes"][x]), "allergens": w["dishes"][x].get("allergens") or []}
                                                                                                       for x in c.get("dish_ids") or [] if x in w["dishes"]]} for c in menu.get("courses") or []]})
    by_table: dict = {}
    for p in d["preorders"]["rows"]:
        t = by_table.setdefault(p.get("table") or "—", {})
        for ch in p.get("choices") or []:
            n = rc.name_of(w["dishes"].get(ch.get("dish_id")) or {}) or "?"
            t[n] = t.get(n, 0) + 1
    team = {t["id"]: t for t in await ctx.list("team")}
    ep = [x for x in b.get("partners") or [] if x.get("status") != "annule"]
    pmap = {r["id"]: r for r in await svc.decorate_partners(ctx.org_id, await ctx.list("rs_partners", {"id": {"$in": [x["partner_id"] for x in ep]}}), contact=True)} if ep else {}
    partners = [{"name": pmap[x["partner_id"]]["name"], "categories": pmap[x["partner_id"]]["categories"], "phone": pmap[x["partner_id"]].get("phone", ""),
                 "arrival": x.get("arrival", ""), "note": x.get("note", "")} for x in ep if x["partner_id"] in pmap]
    return {"title": ev["title"], "code": ev.get("code"), "client": {"name": " ".join(filter(None, [d["client"].get("first_name"), d["client"].get("last_name")])) or d["client"].get("company", ""),
                                                                      "phone": d["client"].get("phone", ""), "email": d["client"].get("email", "")},
            "date": b["date"], "slot": b.get("slot"), "times": {"arrival": b.get("start") or svc.times_of(b)[0], "service": b.get("service_time"), "end": b.get("end") or svc.times_of(b)[1]},
            "establishment": w["establishment"].get("name"), "spaces": [rc.name_of(spaces[s]) for s in b.get("space_ids") or [] if s in spaces], "layout": rc.LAYOUT_LABELS.get(b.get("layout"), ""),
            "covers_guaranteed": b.get("covers_guaranteed"), "covers_estimated": b.get("covers_estimated"), "package": rc.name_of(w["packages"].get(b.get("package_id")) or {}) if b.get("package_id") else "",
            "menus": menus, "preorders_by_table": by_table, "diets": b.get("diets") or [], "allergies": b.get("allergies") or [], "alerts": d["alerts"],
            "beverages": [{"name": rc.name_of(w["extras"][x["extra_id"]]), "qty": x.get("qty")} for x in b.get("extras") or [] if x.get("extra_id") in w["extras"]],
            "corkage_bottles": b.get("corkage_bottles"), "cake_brought": b.get("cake_brought"), "contact_onsite": b.get("contact_onsite"),
            "providers_notes": b.get("providers_notes"), "kitchen_notes": b.get("kitchen_notes"), "notes": b.get("notes"), "partners": partners,
            "staff": [{"role": rc.STAFF_LABELS.get(a["role"], a["role"]), "count": a.get("count"), "hours": a.get("hours"), "members": [team[m].get("name", "") for m in a.get("member_ids") or [] if m in team]}
                      for a in b.get("staff") or []]}


@router.get("/events/{eid}/function-sheet")
async def get_sheet(eid: str, ctx: Ctx = Depends(R)):
    ev = await _ev(ctx, eid)
    versions = await ctx.list("rs_function_sheets", {"event_id": eid}, sort=[("version", -1)], limit=20)
    return {"current": await sheet_content(ctx, ev), "versions": versions}


@router.post("/events/{eid}/function-sheet")
async def snapshot_sheet(eid: str, send: bool = False, ctx: Ctx = Depends(W)):
    """Fige une version de la fiche de fonction ; « envoyer » notifie la cuisine et la salle."""
    ev = await _ev(ctx, eid)
    last = await ctx.list("rs_function_sheets", {"event_id": eid}, sort=[("version", -1)], limit=1)
    v = (last[0]["version"] + 1) if last else 1
    doc = await ctx.insert("rs_function_sheets", {"event_id": eid, "version": v, "snapshot": await sheet_content(ctx, ev), "sent_at": now_iso() if send else None,
                                                  "changed_since_sent": False, "by": ctx.member.get("name")})
    if send:
        await _notify_staff(ctx, eid, f"Fiche de fonction v{v} envoyée : {ev['title']}")
    return doc


def _pdf_sheet(s: dict, version: int | None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape as x
    buf = io.BytesIO()
    st = getSampleStyleSheet()
    docu = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm, title="Fiche de fonction")
    P = lambda t, sty="BodyText": Paragraph(x(str(t or "")), st[sty])  # noqa: E731
    out = [P(f"Fiche de fonction — {s['title']}" + (f" (v{version})" if version else ""), "Title"),
           P(f"{s['date']} · {s['establishment']} · {', '.join(s['spaces'])} · {s['layout']}"),
           P(f"Arrivée {s['times']['arrival']} · Service {s['times'].get('service') or '—'} · Fin {s['times']['end']}"),
           P(f"Couverts garantis : {s.get('covers_guaranteed') or '—'} (estimés : {s.get('covers_estimated') or '—'})"),
           P(f"Client : {s['client']['name']} · {s['client']['phone']} · Contact sur place : {s.get('contact_onsite') or '—'}"), Spacer(1, 6)]
    if s.get("package"):
        out.append(P(f"Formule : {s['package']}", "Heading3"))
    for m in s["menus"]:
        out.append(P(f"Menu {m['name']} × {m['qty']}", "Heading3"))
        for c in m["courses"]:
            out.append(Paragraph(f"<b>{x(c['name'])}</b> : " + " / ".join(x(d['name']) + (f" [{x(', '.join(d['allergens']))}]" if d["allergens"] else "") for d in c["dishes"]), st["BodyText"]))
    if s["preorders_by_table"]:
        out.append(P("Pré-commandes par table", "Heading3"))
        rows = [["Table", "Plats"]] + [[t, ", ".join(f"{n} × {k}" for k, n in sorted(v.items()))] for t, v in sorted(s["preorders_by_table"].items())]
        tb = Table(rows, colWidths=[30 * mm, 150 * mm])
        tb.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, "#999999"), ("BACKGROUND", (0, 0), (-1, 0), "#eeeeee"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        out.append(tb)
    if s["allergies"] or s["diets"]:
        out.append(P("Allergies et régimes", "Heading3"))
        for a in s["allergies"]:
            out.append(P(f"• {a['label']} × {a.get('count', 1)}" + (f" — table {a['table']}" if a.get("table") else "")))
        for d in s["diets"]:
            out.append(P(f"• {d['label']} × {d.get('count', 1)}"))
    for a in s["alerts"]:
        out.append(P(f"⚠ {a['who']} : {a['dish']} contient {', '.join(a['allergens'])}" + (f" — alternative : {', '.join(a['alternatives'])}" if a["alternatives"] else "")))
    if s["beverages"] or s.get("corkage_bottles") or s.get("cake_brought"):
        out.append(P("Boissons et apports du client", "Heading3"))
        for b in s["beverages"]:
            out.append(P(f"• {b['name']}" + (f" × {b['qty']:g}" if b.get("qty") else "")))
        if s.get("corkage_bottles"):
            out.append(P(f"• Bouteilles apportées : {s['corkage_bottles']}"))
        if s.get("cake_brought"):
            out.append(P("• Gâteau apporté par le client"))
    if s["staff"]:
        out.append(P("Brigade", "Heading3"))
        for a in s["staff"]:
            out.append(P(f"• {a['role']} × {a.get('count') or len(a['members'])} — {a.get('hours') or 0:g} h — {', '.join(a['members'])}"))
    if s.get("partners"):
        out.append(P("Prestataires sélectionnés", "Heading3"))
        for pt in s["partners"]:
            out.append(P(f"• {pt['name']}" + (f" ({', '.join(pt['categories'])})" if pt["categories"] else "") + (f" — arrivée {pt['arrival']}" if pt["arrival"] else "")
                         + (f" — {pt['phone']}" if pt["phone"] else "") + (f" — {pt['note']}" if pt["note"] else "")))
    for k, t in (("kitchen_notes", "Notes cuisine"), ("providers_notes", "Prestataires"), ("notes", "Notes")):
        if s.get(k):
            out += [P(t, "Heading3"), P(s[k])]
    docu.build(out)
    return buf.getvalue()


@router.get("/events/{eid}/function-sheet/pdf")
async def sheet_pdf(eid: str, version: int = 0, ctx: Ctx = Depends(R)):
    ev = await _ev(ctx, eid)
    if version:
        v = await db.rs_function_sheets.find_one(ctx.q({"event_id": eid, "version": version}), {"_id": 0})
        if not v:
            raise HTTPException(404, "Version introuvable")
        content = v["snapshot"]
    else:
        content = await sheet_content(ctx, ev)
    return Response(_pdf_sheet(content, version or None), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="fiche-fonction-{ev.get("code", eid)}.pdf"'})


# --- Production, coûts ------------------------------------------------------------------------
@router.get("/events/{eid}/production")
async def event_production(eid: str, ctx: Ctx = Depends(R)):
    d = await _detail(ctx, await _ev(ctx, eid))
    return await _production(ctx, [d["event"]])


async def _production(ctx: Ctx, evs: list) -> dict:
    w = await svc.world(ctx.org_id)
    recipes = {r["id"]: r for r in await ctx.list("rs_recipes")}
    ings = {i["id"]: i for i in await ctx.list("rs_ingredients")}
    counts: dict = {}
    for ev in evs:
        b = ev["restaurant"]
        pre = await ctx.list("rs_preorders", {"event_id": ev["id"]})
        for k, v in rc.dish_counts({**b, "covers": b.get("covers_guaranteed") or b.get("covers_estimated") or 0}, w["menus"], pre).items():
            counts[k] = counts.get(k, 0) + v
    out = rc.production(counts, w["dishes"], recipes, ings)
    out["events"] = [{"id": e["id"], "title": e["title"], "date": e["restaurant"]["date"]} for e in evs]
    out["dishes"] = [{"name": rc.name_of(w["dishes"][k]), "portions": v} for k, v in counts.items() if k in w["dishes"]]
    return out


@router.get("/production")
async def period_production(start: str = "", end: str = "", ctx: Ctx = Depends(R)):
    start = start or now_iso()[:10]
    end = end or rc.plus_days(start, 7)
    evs = await ctx.list("events", {"restaurant.date": {"$gte": start, "$lte": end}, "status": {"$nin": ["annule", "perdu"]}})
    return await _production(ctx, evs)


@router.get("/costs")
async def costs(ctx: Ctx = Depends(R)):
    if not _costs(ctx):
        raise HTTPException(403, "Réservé aux profils autorisés à voir les coûts")
    st = await svc.settings(ctx.org_id)
    ings = {i["id"]: i for i in await ctx.list("rs_ingredients")}
    recs = {r["id"]: r for r in await ctx.list("rs_recipes")}
    dishes = {d["id"]: d for d in await ctx.list("rs_dishes")}
    rcost = {}
    for rid, r in recs.items():
        try:
            rcost[rid] = rc.recipe_cost(r, ings, recs)["per_portion"]
        except rc.CostError:
            rcost[rid] = 0.0
    rows = []
    for d in dishes.values():
        cost = rcost.get(d.get("recipe_id") or "")
        rt = rc.ratio(cost or 0, d.get("price") or 0) if cost is not None else None
        rows.append({"type": "dish", "id": d["id"], "name": rc.name_of(d), "unit_cost": cost, "price": d.get("price"), "margin_percent": rt, "alert": bool(rt and rt > st["food_cost_alert"])})
    for m in await ctx.list("rs_menus"):
        cost = rc.menu_cost(m, dishes, rcost)
        rt = rc.ratio(cost, m.get("price") or 0)
        rows.append({"type": "menu", "id": m["id"], "name": rc.name_of(m), "unit_cost": cost, "price": m.get("price"), "margin_percent": rt, "alert": bool(rt and rt > st["food_cost_alert"])})
    return {"rows": rows, "threshold": st["food_cost_alert"]}


# --- Brigade --------------------------------------------------------------------------------
@router.get("/events/{eid}/staff")
async def event_staff(eid: str, ctx: Ctx = Depends(R)):
    d = await _detail(ctx, await _ev(ctx, eid))
    return {"needs": d["staff_needs"], "assigned": d["block"].get("staff") or [], "team": [{"id": t["id"], "name": t.get("name", "")} for t in await ctx.list("team")]}


@router.post("/events/{eid}/staff/apply-needs")
async def apply_needs(eid: str, ctx: Ctx = Depends(W)):
    """Reprend les besoins calculés par les ratios dans les affectations (sans toucher aux membres déjà affectés)."""
    ev = await _ev(ctx, eid)
    d = await _detail(ctx, ev)
    cur = {a["role"]: a for a in d["block"].get("staff") or []}
    hours = (rc._minutes(svc.times_of(d["block"])[1]) - rc._minutes(svc.times_of(d["block"])[0])) % 1440 / 60 + 1
    staff = [{**cur.get(n["role"], {"member_ids": [], "hours": round(hours, 1)}), "role": n["role"], "count": n["count"]} for n in d["staff_needs"]]
    staff += [a for r, a in cur.items() if r not in {n["role"] for n in d["staff_needs"]}]
    await save_block(ctx, ev, {**d["block"], "staff": staff}, force=True)
    return await event_staff(eid, ctx)


# --- Annulation -------------------------------------------------------------------------------
class CancelIn(_M):
    reason: str = Field("", max_length=300)
    when: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    refund_amount: Optional[float] = Field(None, ge=0)
    confirm: bool = False


@router.post("/events/{eid}/cancel")
async def cancel_event(eid: str, body: CancelIn, ctx: Ctx = Depends(W)):
    """Sans « confirm » : aperçu (somme retenue, remboursement). Avec : espace libéré, événement annulé, remboursement Stripe si payé en ligne."""
    ev = await _ev(ctx, eid)
    d = await _detail(ctx, ev)
    when = datetime.strptime(body.when, "%Y-%m-%d").replace(tzinfo=timezone.utc) if body.when else None
    quote = next((q for q in d["quotes"] if q["status"] == "accepte"), d["quotes"][0] if d["quotes"] else None)
    total = float((quote or {}).get("total_ttc") or d["calc"]["total_ttc"])
    res = rc.cancellation(d["cancellation_policy"], d["block"]["date"], d["paid"], total, total, when)
    if not body.confirm:
        return res
    if not (ctx.can("finance:write") or ctx.role in ("admin", "gerant")):
        raise HTTPException(403, "Le remboursement est réservé aux profils autorisés (finance)")
    amount = res["refund"] if body.refund_amount is None else min(body.refund_amount, d["paid"])
    refunds = []
    if amount > 0:
        for p in await ctx.list("rs_payments", {"event_id": eid, "status": "paid"}):
            left = rc.r2((p.get("amount") or 0) - (p.get("refunded") or 0))
            take = min(left, amount - sum(r["amount"] for r in refunds))
            if take <= 0:
                continue
            r = await svc.refund(ctx.org_id, p, take)
            await db.rs_payments.update_one(ctx.q({"id": p["id"]}), {"$inc": {"refunded": take}, "$push": {"refunds": {"id": r["id"], "amount": take, "at": now_iso(), "by": ctx.member.get("name")}}})
            refunds.append(r)
    await svc.sync_booking(ctx.org_id, eid, {**d["block"], "space_ids": []})
    await db.events.update_one(ctx.q({"id": eid}), {"$set": {"status": "annule", "cancel": {**res, "reason": body.reason, "refunded": sum(r["amount"] for r in refunds), "at": now_iso(), "by": ctx.member.get("name")}, "updated_at": now_iso()},
                                                    "$push": {"history": hist(ctx, "Annulation", f"Annulé ({body.reason or 'sans motif'}) — retenu {res['retained']:.2f}, remboursé {sum(r['amount'] for r in refunds):.2f}")}})
    await audit(ctx.org_id, ctx.member, "restaurant_cancel", ev["title"], json.dumps({"retained": res["retained"], "refunded": sum(r["amount"] for r in refunds)}))
    return {**res, "cancelled": True, "refunds": refunds, "manual_refund_due": rc.r2(amount - sum(r["amount"] for r in refunds))}


# --- Liens clients (préparation, invités, questionnaire) ---------------------------------------
@router.post("/events/{eid}/links/{kind}")
async def event_link(eid: str, kind: Literal["prep", "guests", "survey"], send: bool = False, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    token = await svc.make_link(ctx.org_id, kind, eid)
    url = svc.url_for(kind, token)
    sent = False
    if kind == "survey":
        await db.rs_surveys.update_one(ctx.q({"event_id": eid}), {"$setOnInsert": {"id": new_id(), "org_id": ctx.org_id, "event_id": eid, "created_at": now_iso(), "submitted_at": None}}, upsert=True)
    if send:
        org = await svc.org_of(ctx.org_id)
        c = await svc.client_of(ctx.org_id, ev)
        l = svc.lang2(c.get("language"))
        subj = {"prep": ("Préparez votre événement", "Prepare your event"), "guests": ("Lien pour vos invités", "Link for your guests"), "survey": ("Votre avis", "Your feedback")}[kind]
        sent = await svc.mail(org, c.get("email", ""), (subj[1] if l == "en" else subj[0]) + f" — {ev['title']}",
                              (f"Hello,\n\nHere is your link: {url}\n\n{org.get('name', '')}" if l == "en" else f"Bonjour,\n\nVoici votre lien : {url}\n\n{org.get('name', '')}"))
    return {"url": url, "sent": sent}


@router.post("/events/{eid}/payment-link")
async def payment_link(eid: str, kind: Literal["deposit", "balance"] = "deposit", ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    return await _pay_link(ctx.org_id, ev, kind)


async def _pay_link(org_id: str, ev: dict, kind: str) -> dict:
    q = await db.quotes.find_one({"org_id": org_id, "event_id": ev["id"], "status": {"$in": ["accepte", "envoye", "brouillon"]}, "deleted_at": None}, {"_id": 0}, sort=[("created_at", -1)])
    if not q:
        raise HTTPException(400, "Aucun devis pour cet événement")
    paid = await svc.paid_total(org_id, ev["id"])
    total = float(q.get("total_ttc") or 0)
    amount = rc.r2(total * float(q.get("deposit_percent") or 0) / 100 - paid) if kind == "deposit" else rc.r2(total - paid)
    c = await svc.client_of(org_id, ev)
    tok = await svc.make_link(org_id, "prep", ev["id"])
    base = svc.url_for("prep", tok)
    comp = await svc.compute(org_id, ev["restaurant"])
    return await svc.checkout(org_id, ev, q, kind, amount, comp["calc"]["currency"], f"{base}?paid=1", f"{base}?paid=0", c.get("email", ""))


# --- Pré-commandes ----------------------------------------------------------------------------
class Choice(_M):
    course: str = Field("", max_length=80)
    dish_id: str = Field("", max_length=64)


class PreorderIn(_M):
    guest_name: str = Field(min_length=1, max_length=120)
    table: str = Field("", max_length=40)
    choices: List[Choice] = Field([], max_length=12)
    allergies: str = Field("", max_length=300)
    diets: List[str] = Field([], max_length=8)


async def validate_preorder(org_id: str, block: dict, body: PreorderIn) -> dict:
    w = await svc.world(org_id)
    allowed = {d for m in block.get("menus") or [] for c in (w["menus"].get(m.get("menu_id")) or {}).get("courses") or [] for d in c.get("dish_ids") or []}
    if any(ch.dish_id and ch.dish_id not in allowed for ch in body.choices):
        raise HTTPException(400, "Plat hors du menu choisi")
    d = body.model_dump()
    d["allergens"] = sorted(rc.allergens_in(body.allergies))
    d["diets"] = [x for x in d["diets"] if x in rc.DIET_KEYS]
    return d


@router.get("/events/{eid}/preorders")
async def list_preorders(eid: str, ctx: Ctx = Depends(R)):
    await _ev(ctx, eid)
    return await ctx.list("rs_preorders", {"event_id": eid}, sort=[("table", 1), ("guest_name", 1)])


@router.post("/events/{eid}/preorders", status_code=201)
async def add_preorder(eid: str, body: PreorderIn, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    d = await validate_preorder(ctx.org_id, ev["restaurant"], body)
    doc = await ctx.insert("rs_preorders", {**d, "event_id": eid, "submitted_at": now_iso(), "by": ctx.member.get("name")})
    await _mark_sheet_changed(ctx, eid)
    return doc


@router.put("/events/{eid}/preorders/{pid}")
async def update_preorder(eid: str, pid: str, body: PreorderIn, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    d = await validate_preorder(ctx.org_id, ev["restaurant"], body)
    await _mark_sheet_changed(ctx, eid)
    return await ctx.update("rs_preorders", pid, d)


@router.delete("/events/{eid}/preorders/{pid}")
async def delete_preorder(eid: str, pid: str, ctx: Ctx = Depends(W)):
    await _ev(ctx, eid)
    await ctx.delete("rs_preorders", pid)
    return {"ok": True}


# --- Menus imprimés et marque-places ------------------------------------------------------------
def _pdf_menu(title: str, date_txt: str, org_name: str, menus: list, color: str = "#1f2937") -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A5
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    W_, H_ = A5
    for m in menus or [{"name": "", "courses": []}]:
        c.setFillColor(HexColor(color if color.startswith("#") and len(color) == 7 else "#1f2937"))
        c.setFont("Times-Bold", 22)
        c.drawCentredString(W_ / 2, H_ - 70, title[:60])
        c.setFont("Times-Italic", 12)
        c.drawCentredString(W_ / 2, H_ - 90, date_txt)
        c.setFont("Times-Roman", 11)
        c.drawCentredString(W_ / 2, H_ - 108, m.get("name", ""))
        y = H_ - 150
        for course in m.get("courses") or []:
            c.setFont("Times-Bold", 13)
            c.drawCentredString(W_ / 2, y, course["name"][:60])
            y -= 18
            c.setFont("Times-Roman", 11)
            for d in course["dishes"]:
                c.drawCentredString(W_ / 2, y, d["name"][:70])
                y -= 15
            y -= 12
        c.setFont("Times-Italic", 9)
        c.drawCentredString(W_ / 2, 30, org_name)
        c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_cards(title: str, guests: list) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W_, H_ = A4
    cw, ch = W_ / 2, H_ / 5
    for i, g in enumerate(guests):
        if i and i % 10 == 0:
            c.showPage()
        col, row = i % 2, (i % 10) // 2
        x, y = col * cw, H_ - (row + 1) * ch
        c.setDash(2, 3)
        c.rect(x + 8, y + 8, cw - 16, ch - 16)
        c.setDash()
        c.setFont("Times-Bold", 18)
        c.drawCentredString(x + cw / 2, y + ch / 2 + 6, g["guest_name"][:40])
        c.setFont("Times-Italic", 10)
        c.drawCentredString(x + cw / 2, y + ch / 2 - 12, " · ".join(filter(None, [f"Table {g['table']}" if g.get("table") else "", g.get("dish", "")]))[:70])
        c.setFont("Times-Roman", 8)
        c.drawCentredString(x + cw / 2, y + 18, title[:60])
    c.showPage()
    c.save()
    return buf.getvalue()


async def menu_pdf_bytes(org_id: str, ev: dict, title: str = "") -> bytes:
    w = await svc.world(org_id, ev["restaurant"].get("establishment_id"))
    c = await svc.client_of(org_id, ev)
    l = svc.lang2(c.get("language"))
    menus = []
    for m in ev["restaurant"].get("menus") or []:
        menu = w["menus"].get(m.get("menu_id"))
        if menu:
            menus.append({"name": rc.name_of(menu, l), "courses": [{"name": rc.name_of(cs, l) if isinstance(cs.get("name"), dict) else cs.get("name", ""),
                                                                   "dishes": [{"name": rc.name_of(w["dishes"][x], l)} for x in cs.get("dish_ids") or [] if x in w["dishes"]]} for cs in menu.get("courses") or []]})
    d = datetime.strptime(ev["restaurant"]["date"], "%Y-%m-%d")
    return _pdf_menu(title or ev["restaurant"].get("print_title") or ev["title"], d.strftime("%d/%m/%Y"), w["establishment"].get("name", ""), menus, w["establishment"].get("color") or "#1f2937")


async def cards_pdf_bytes(org_id: str, ev: dict) -> bytes:
    w = await svc.world(org_id)
    pre = await db.rs_preorders.find({"org_id": org_id, "event_id": ev["id"]}, {"_id": 0}).sort([("table", 1), ("guest_name", 1)]).to_list(5000)
    rows = [{"guest_name": p["guest_name"], "table": p.get("table", ""), "dish": " / ".join(rc.name_of(w["dishes"][ch["dish_id"]]) for ch in p.get("choices") or [] if ch.get("dish_id") in w["dishes"] and (w["dishes"][ch["dish_id"]].get("category") == "plat"))} for p in pre]
    if not rows:
        raise HTTPException(400, "Aucun invité enregistré : activez la pré-commande ou ajoutez les invités")
    return _pdf_cards(ev["restaurant"].get("print_title") or ev["title"], rows)


class PrintIn(_M):
    title: str = Field("", max_length=80)


@router.post("/events/{eid}/print-title")
async def set_print_title(eid: str, body: PrintIn, ctx: Ctx = Depends(W)):
    await _ev(ctx, eid)
    await db.events.update_one(ctx.q({"id": eid}), {"$set": {"restaurant.print_title": body.title}})
    return {"ok": True}


@router.get("/events/{eid}/menus/pdf")
async def menus_pdf(eid: str, ctx: Ctx = Depends(R)):
    ev = await _ev(ctx, eid)
    return Response(await menu_pdf_bytes(ctx.org_id, ev), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="menus-{ev.get("code", eid)}.pdf"'})


@router.get("/events/{eid}/place-cards/pdf")
async def cards_pdf(eid: str, ctx: Ctx = Depends(R)):
    ev = await _ev(ctx, eid)
    return Response(await cards_pdf_bytes(ctx.org_id, ev), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="marque-places-{ev.get("code", eid)}.pdf"'})


# --- Relances ---------------------------------------------------------------------------------
@router.post("/events/{eid}/reminders/run")
async def run_reminders(eid: str, dry: bool = True, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    return await svc.reminders_for_event(await svc.org_of(ctx.org_id), ev, dry=dry)


# --- Paiement en ligne : connexion du compte Stripe de la société --------------------------------
@router.get("/stripe")
async def stripe_state(ctx: Ctx = Depends(R)):
    return await svc.stripe_status(ctx.org_id)


@router.post("/stripe/connect")
async def stripe_connect(ctx: Ctx = Depends(W)):
    if ctx.role not in ("admin", "gerant"):
        raise HTTPException(403, "Réservé aux gérants et administrateurs")
    res = await svc.stripe_connect_link(ctx.org_id, f"{svc.app_url()}/restaurant/reglages?stripe=1")
    await audit(ctx.org_id, ctx.member, "restaurant_stripe_connect", res["account_id"])
    return res


# --- Tableau de bord --------------------------------------------------------------------------
@router.get("/dashboard")
async def dashboard(ctx: Ctx = Depends(R)):
    today = now_iso()[:10]
    month = today[:7]
    evs = await ctx.list("events", {"restaurant": {"$exists": True}})
    quotes = {q["event_id"]: q for q in await ctx.list("quotes", {"event_id": {"$in": [e["id"] for e in evs]}}, sort=[("created_at", 1)])}
    bookings = await ctx.list("rs_bookings", {"status": {"$in": ["option", "confirmed"]}})
    spaces = [s for s in await ctx.list("rs_spaces") if s.get("kind") != "guest_room_block" and s.get("active", True)]
    soon = rc.plus_days(today, 2)
    upcoming = [e for e in evs if e["restaurant"].get("date", "") >= today and e["status"] not in ("annule", "perdu")]
    week_end = rc.plus_days(today, 7)
    month_evs = [e for e in evs if e["restaurant"].get("date", "")[:7] == month and e["status"] not in ("annule", "perdu", "demande")]
    rev = sum(float((quotes.get(e["id"]) or {}).get("total_ht") or 0) for e in month_evs)
    covers = sum(int(e["restaurant"].get("covers_guaranteed") or e["restaurant"].get("covers_estimated") or 0) for e in month_evs)
    days30 = [rc.plus_days(today, i) for i in range(30)]
    used = sum(1 for b in bookings if b["date"] in days30 for _ in b.get("space_ids") or [])
    surveys = [s for s in await ctx.list("rs_surveys", {"submitted_at": {"$ne": None}}) if s.get("score")]
    pre_missing = []
    for e in upcoming:
        b = e["restaurant"]
        if b.get("preorder_enabled"):
            n = await db.rs_preorders.count_documents(ctx.q({"event_id": e["id"]}))
            exp = int(b.get("covers_guaranteed") or b.get("covers_estimated") or 0)
            if n < exp:
                pre_missing.append({"id": e["id"], "title": e["title"], "missing": exp - n})
    short = lambda e: {"id": e["id"], "title": e["title"], "date": e["restaurant"].get("date"), "status": e["status"]}  # noqa: E731
    deposits = []
    for e in upcoming:
        q = quotes.get(e["id"])
        if q and q.get("status") == "accepte" and await svc.paid_total(ctx.org_id, e["id"]) <= 0 and float(q.get("deposit_percent") or 0) > 0:
            deposits.append(short(e))
    return {
        "pending_requests": [short(e) for e in evs if e["status"] == "demande" and e["restaurant"].get("date", "") >= today],
        "options_expiring": [{**short(next((e for e in evs if e["id"] == b.get("event_id")), {"id": b.get("event_id"), "title": "", "restaurant": {}, "status": ""})), "expires_at": b.get("option_expires_at")}
                             for b in bookings if b["status"] == "option" and b.get("option_expires_at") and b["option_expires_at"][:10] <= soon],
        "deposits_pending": deposits,
        "occupancy_30d": round(used / (len(spaces) * 30 * 2) * 100, 1) if spaces else 0,
        "month_revenue_ht": rc.r2(rev), "upcoming_revenue_ht": rc.r2(sum(float((quotes.get(e["id"]) or {}).get("total_ht") or 0) for e in upcoming if e["status"] != "demande")),
        "avg_ticket_per_cover": rc.r2(rev / covers) if covers else None,
        "covers_to_confirm": [short(e) for e in upcoming if not e["restaurant"].get("covers_guaranteed") and e["restaurant"].get("guarantee_deadline", "9999") <= rc.plus_days(today, 7)],
        "preorders_incomplete": pre_missing, "satisfaction": round(sum(s["score"] for s in surveys) / len(surveys), 2) if surveys else None,
        "week_without_staff": [short(e) for e in upcoming if e["restaurant"].get("date", "") <= week_end and not any(a.get("member_ids") for a in e["restaurant"].get("staff") or [])],
        "food_cost_ratio": await _avg_ratio(ctx) if _costs(ctx) else None,
    }


async def _avg_ratio(ctx: Ctx):
    try:
        rows = [r["margin_percent"] for r in (await costs(ctx))["rows"] if r["type"] == "menu" and r.get("margin_percent")]
    except HTTPException:
        return None
    return round(sum(rows) / len(rows), 1) if rows else None


# ---------------------------------------------------------------------------------------------
# Intelligence artificielle (propositions à valider, jamais appliquées automatiquement)
# ---------------------------------------------------------------------------------------------
AI_MODEL = lambda: os.environ.get("RESTAURANT_AI_MODEL") or os.environ.get("CLAUDE_MODEL") or "claude-haiku-5-5"  # noqa: E731


async def _ai_json(system: str, content, max_tokens: int = 1500) -> dict:
    import messaging_core as mc
    from security import DATA_GUARD
    try:
        r = await mc.claude().messages.create(model=AI_MODEL(), max_tokens=max_tokens, system=f"{system} {DATA_GUARD} Réponds uniquement par un objet JSON valide, sans texte autour.",
                                             messages=[{"role": "user", "content": content}])
        txt = "".join(b.text for b in r.content if b.type == "text").strip()
        txt = txt[txt.find("{"): txt.rfind("}") + 1]
        return json.loads(txt)
    except HTTPException:
        raise
    except Exception as exc:
        mc.ai_fail(exc)


class TextIn(_M):
    text: str = Field(min_length=3, max_length=12000)


@router.post("/ai/analyze")
async def ai_analyze(body: TextIn, ctx: Ctx = Depends(W)):
    ests = await ctx.list("rs_establishments")
    pkgs = await ctx.list("rs_packages")
    spaces = await ctx.list("rs_spaces")
    out = await _ai_json(
        f"Tu analyses une demande d'événement reçue par un restaurant. Nous sommes le {now_iso()[:10]}. Champs : client {{first_name,last_name,company,email,phone,language (fr-FR|en-US)}}, "
        f"event_type parmi {rc.EVENT_TYPES}, date (AAAA-MM-JJ ou vide), slot (midi|soir|journee|brunch), covers (entier), budget_per_person (nombre ou null), budget_total (nombre ou null), "
        "layout (seated|banquet|standing|theatre|u_shape), diets [{label,count}], allergies [{label,count}], space_hint (nom d'espace cité ou vide), package_hint (formule citée ou vide), "
        "questions_to_ask (liste des informations manquantes pour faire un devis), summary (une phrase).", body.text, 1200)
    sp = next((s for s in spaces if out.get("space_hint") and out["space_hint"].lower() in rc.name_of(s).lower()), None)
    pk = next((p for p in pkgs if out.get("package_hint") and out["package_hint"].lower() in rc.name_of(p).lower()), None)
    out["suggested"] = {"establishment_id": (sp or {}).get("establishment_id") or (ests[0]["id"] if len(ests) == 1 else ""), "space_ids": [sp["id"]] if sp else [], "package_id": (pk or {}).get("id", "")}
    return out


class MenuSuggestIn(_M):
    budget_per_person: float = Field(0, ge=0)
    covers: int = Field(0, ge=0)
    diets: List[str] = []
    allergies: List[str] = []
    season: str = Field("", max_length=40)
    event_type: str = Field("", max_length=60)


@router.post("/ai/menu-suggest")
async def ai_menu(body: MenuSuggestIn, ctx: Ctx = Depends(R)):
    dishes = [d for d in await ctx.list("rs_dishes") if d.get("active", True)]
    if not dishes:
        raise HTTPException(400, "Ajoutez d'abord des plats à la carte")
    menus = await ctx.list("rs_menus")
    catalog = [{"id": d["id"], "name": rc.name_of(d), "category": d["category"], "allergens": d.get("allergens"), "diets": d.get("diets"), "price": d.get("price")} for d in dishes]
    out = await _ai_json("Tu proposes un menu de groupe pour un restaurant, en utilisant UNIQUEMENT les plats fournis (par leur id). Respecte strictement les allergies et régimes. "
                         "Format : {\"courses\":[{\"name\":\"Entrée\",\"dish_ids\":[...],\"choice_count\":1}],\"existing_menu_id\":\"id d'un menu existant adapté ou vide\",\"price_per_person\":nombre,\"rationale\":\"…\"}",
                         json.dumps({"demande": body.model_dump(), "plats": catalog, "menus_existants": [{"id": m["id"], "name": rc.name_of(m), "price": m.get("price")} for m in menus]}, ensure_ascii=False), 1200)
    ids = {d["id"] for d in dishes}
    for c in out.get("courses") or []:
        c["dish_ids"] = [x for x in c.get("dish_ids") or [] if x in ids]
    blocked = set().union(*[rc.allergens_in(a) for a in body.allergies]) if body.allergies else set()
    by = {d["id"]: d for d in dishes}
    out["warnings"] = [f"{rc.name_of(by[x])} contient {', '.join(sorted(set(by[x].get('allergens') or []) & blocked))}" for c in out.get("courses") or [] for x in c["dish_ids"] if set(by[x].get("allergens") or []) & blocked]
    return out


@router.post("/ai/import-menu")
async def ai_import_menu(file: UploadFile = File(...), ctx: Ctx = Depends(W)):
    """Carte en PDF ou photo -> plats proposés (validation un par un côté interface, rien n'est créé ici)."""
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "Fichier trop volumineux (15 Mo maximum)")
    mt = (file.content_type or "").lower()
    b64 = base64.b64encode(data).decode()
    if mt == "application/pdf" or (file.filename or "").lower().endswith(".pdf"):
        part = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    elif mt in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        part = {"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}}
    else:
        raise HTTPException(400, "Format accepté : PDF, JPEG, PNG ou WebP")
    out = await _ai_json("Tu lis la carte d'un restaurant. Pour chaque plat : name_fr, name_en (traduction), category parmi " + str(rc.DISH_CATEGORIES) +
                         ", description_fr, description_en, price (nombre TTC lu sur la carte ou null), allergens (clés parmi " + str(rc.ALLERGEN_KEYS) +
                         " : seulement ceux probables d'après les ingrédients cités), diets (clés parmi " + str(rc.DIET_KEYS) + "). Format : {\"dishes\":[...]}",
                         [part, {"type": "text", "text": "Extrais les plats de cette carte."}], 4000)
    rows = []
    for d in out.get("dishes") or []:
        rows.append({"name": {"fr": str(d.get("name_fr") or "")[:300], "en": str(d.get("name_en") or "")[:300]}, "category": d.get("category") if d.get("category") in rc.DISH_CATEGORIES else "plat",
                     "description": {"fr": str(d.get("description_fr") or "")[:4000], "en": str(d.get("description_en") or "")[:4000]}, "price_ttc_read": d.get("price"),
                     "allergens": [a for a in d.get("allergens") or [] if a in rc.ALLERGEN_KEYS], "diets": [x for x in d.get("diets") or [] if x in rc.DIET_KEYS], "ai_proposal": True})
    return {"dishes": rows, "note": "Propositions de l'IA : vérifiez chaque plat, notamment les allergènes, avant de l'enregistrer. Les prix lus sont TTC."}


class RecipeSuggestIn(_M):
    name: str = Field(min_length=1, max_length=160)
    portions: int = Field(4, ge=1, le=500)


@router.post("/ai/recipe-suggest")
async def ai_recipe(body: RecipeSuggestIn, ctx: Ctx = Depends(R)):
    ings = await ctx.list("rs_ingredients")
    out = await _ai_json("Tu proposes la fiche technique d'un plat de restaurant : lines [{name, qty, unit (g|kg|ml|cl|l|piece)}], steps (texte), prep_minutes. "
                         "Rapproche chaque ingrédient d'un ingrédient existant quand c'est le même produit (champ ingredient_id), sinon laisse vide.",
                         json.dumps({"plat": body.name, "portions": body.portions, "ingredients_existants": [{"id": i["id"], "name": i["name"], "unit": i["unit"]} for i in ings]}, ensure_ascii=False), 1500)
    ids = {i["id"] for i in ings}
    for l in out.get("lines") or []:
        if l.get("ingredient_id") not in ids:
            l["ingredient_id"] = ""
    return {**out, "portions": body.portions, "note": "Proposition à vérifier (quantités, rendement) avant d'enregistrer la fiche."}


@router.post("/ai/reply/{eid}")
async def ai_reply(eid: str, ctx: Ctx = Depends(W)):
    ev = await _ev(ctx, eid)
    d = await _detail(ctx, ev)
    org = await svc.org_of(ctx.org_id)
    pk = [{"name": rc.name_of(p), "price": p.get("price"), "pricing": p.get("pricing")} for p in await ctx.list("rs_packages") if p.get("active", True)]
    l = svc.lang2(d["client"].get("language"))
    import messaging_core as mc
    try:
        r = await mc.claude().messages.create(model=AI_MODEL(), max_tokens=900, system=(
            f"Tu rédiges la réponse du restaurant « {d['establishment'].get('name') or org.get('name', '')} » à une demande d'événement, en {'anglais' if l == 'en' else 'français'}. "
            "Ton chaleureux et professionnel, vouvoiement, concis. N'invente aucun prix ni disponibilité : utilise uniquement les données fournies, mets entre [crochets] ce qui est à compléter. "
            "Texte brut, sans objet ni signature."), messages=[{"role": "user", "content": json.dumps({
                "evenement": {"date": d["block"]["date"], "type": d["block"].get("event_type"), "couverts": d["preorders"]["expected"], "espaces": [rc.name_of(s) for s in (await svc.world(ctx.org_id))["spaces"] if s["id"] in d["block"].get("space_ids", [])],
                              "disponible": bool(d["booking"]), "estimation_ttc": d["calc"]["total_ttc"], "devise": d["calc"]["currency"]}, "formules": pk}, ensure_ascii=False)}])
        return {"text": "".join(b.text for b in r.content if b.type == "text").strip()}
    except HTTPException:
        raise
    except Exception as exc:
        mc.ai_fail(exc)


@router.get("/events/{eid}/alerts")
async def alerts(eid: str, ctx: Ctx = Depends(R)):
    return (await _detail(ctx, await _ev(ctx, eid)))["alerts"]
