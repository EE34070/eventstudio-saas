"""Console plateforme (/api/platform/*) : réservée aux comptes `users.platform_role = "admin"` (l'éditeur).

Sociétés (liste, fiche, modules et options, logiciel métier, suspension, verrouillage), logiciels métier, démos,
accès support (« entrer » dans une société avec les droits administrateur), journal. Toutes les écritures sont
journalisées dans platform.platform_audit ; l'accès support l'est aussi dans le journal de la société.

Le rôle n'est attribué qu'en base (script `python -m scripts_saas.grant_platform_admin <email>`), jamais par l'API.
Une société verrouillée (Exclusivity Events, Le Frenchie) est en lecture seule dans la console.
"""
from __future__ import annotations

import re
from typing import Dict, List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import plans
import platform_core as pc
import tenant_router as tenants
from core import MODULE_IDS, audit, current_member, db, new_id, now_iso

router = APIRouter(prefix="/api/platform")


async def admin(member: dict = Depends(current_member)) -> dict:
    if member.get("platform_role") != "admin":
        raise HTTPException(403, "Réservé à l'éditeur du logiciel")
    return member


async def journal(m: dict, action: str, target: str = "", detail: str = "", org_id: str = "") -> None:
    await db.platform_audit.insert_one({"id": new_id(), "at": now_iso(), "actor_id": m["user_id"], "actor": m.get("name") or m.get("email"),
                                        "action": action, "org_id": org_id, "target": target[:200], "detail": detail[:1000]})


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------------------------------------
# Logiciels métier
# ---------------------------------------------------------------------------------------------
async def products() -> list:
    if not await db.products.count_documents({}):
        for p in pc.DEFAULT_PRODUCTS:
            await db.products.update_one({"key": p["key"]}, {"$setOnInsert": {**p, "created_at": now_iso()}}, upsert=True)
    return await db.products.find({}, {"_id": 0}).sort("name", 1).to_list(200)


async def product(key: str) -> dict:
    await products()
    p = await db.products.find_one({"key": key}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Logiciel métier introuvable")
    return p


class ProductIn(_M):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")
    name: str = Field(min_length=2, max_length=80)
    description: str = Field("", max_length=400)
    color: str = Field("#1f2937", pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str = Field("", max_length=30)
    logo_url: str = Field("", max_length=500)
    sections: List[str] = Field([], max_length=60)
    modules: List[str] = Field([], max_length=20)
    removed_features: List[str] = Field([], max_length=60)
    vocabulary: Dict[str, str] = {}


def _clean_product(d: dict) -> dict:
    bad = [s for s in d["sections"] if s not in pc.ALL_SECTIONS] + [m for m in d["modules"] if m not in MODULE_IDS] + [f for f in d["removed_features"] if f not in pc.FEATURES]
    if bad:
        raise HTTPException(400, f"Valeurs inconnues : {', '.join(bad)}")
    d["vocabulary"] = {k[:30]: v[:60] for k, v in list(d["vocabulary"].items())[:20]}
    return d


@router.get("/products")
async def list_products(m: dict = Depends(admin)):
    rows = await products()
    for p in rows:
        p["orgs"] = await db.orgs.count_documents({"product_key": p["key"]})
    return rows


@router.post("/products", status_code=201)
async def create_product(body: ProductIn, m: dict = Depends(admin)):
    await products()
    if await db.products.find_one({"key": body.key}):
        raise HTTPException(409, "Cette clé existe déjà")
    d = _clean_product(body.model_dump())
    await db.products.insert_one({**d, "created_at": now_iso()})
    await journal(m, "product_create", d["name"])
    return await product(body.key)


@router.put("/products/{key}")
async def update_product(key: str, body: ProductIn, m: dict = Depends(admin)):
    await product(key)
    d = _clean_product({**body.model_dump(), "key": key})
    await db.products.update_one({"key": key}, {"$set": {**d, "updated_at": now_iso()}})
    await journal(m, "product_update", d["name"], "Les sociétés existantes ne changent pas tant que le logiciel n'est pas réappliqué")
    return await product(key)


@router.delete("/products/{key}")
async def delete_product(key: str, m: dict = Depends(admin)):
    p = await product(key)
    if await db.orgs.count_documents({"product_key": key}):
        raise HTTPException(409, "Des sociétés utilisent ce logiciel métier")
    await db.products.delete_one({"key": key})
    await journal(m, "product_delete", p["name"])
    return {"ok": True}


@router.get("/products/{key}/apply")
async def product_apply_preview(key: str, m: dict = Depends(admin)):
    """Différences, société par société, si l'on réappliquait le logiciel métier modifié."""
    p = await product(key)
    cfg = pc.config_from_product(p)
    out = []
    for o in await db.orgs.find({"product_key": key}, {"_id": 0}).to_list(2000):
        d = pc.diff(o, cfg)
        out.append({"org_id": o["id"], "name": o.get("name"), "locked": bool(o.get("platform_locked")), "diff": d, "unchanged": pc.empty_diff(d)})
    return out


class ApplyIn(_M):
    org_ids: List[str] = Field(min_length=1, max_length=2000)


@router.post("/products/{key}/apply")
async def product_apply(key: str, body: ApplyIn, m: dict = Depends(admin)):
    p = await product(key)
    cfg = pc.config_from_product(p)
    done = []
    for oid in body.org_ids:
        o = await db.orgs.find_one({"id": oid, "product_key": key}, {"_id": 0})
        if not o or o.get("platform_locked"):
            continue
        await _write_config(m, o, cfg, f"Logiciel « {p['name']} » réappliqué")
        done.append(oid)
    return {"applied": done}


# ---------------------------------------------------------------------------------------------
# Sociétés
# ---------------------------------------------------------------------------------------------
async def _org(oid: str) -> dict:
    o = await db.orgs.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Société introuvable")
    return o


@router.get("/orgs")
async def list_orgs(q: str = "", m: dict = Depends(admin)):
    f: dict = {}
    if q:
        f["name"] = {"$regex": re.escape(q[:60]), "$options": "i"}
    rows = await db.orgs.find(f, {"_id": 0, "id": 1, "name": 1, "city": 1, "product_key": 1, "modules": 1, "subscription": 1, "platform_status": 1,
                                  "platform_locked": 1, "is_demo": 1, "created_at": 1}).sort("name", 1).to_list(5000)
    prods = {p["key"]: p["name"] for p in await products()}
    out = []
    for o in rows:
        users = await db.users.find({"org_id": o["id"], "status": {"$nin": ["suspended", "disabled", "deleted"]}}, {"_id": 0, "last_login_at": 1, "role": 1}).to_list(2000)
        staff = [u for u in users if u.get("role") not in ("client", "provider")]
        out.append({**{k: o.get(k) for k in ("id", "name", "city", "product_key", "modules", "is_demo", "created_at")}, "product": prods.get(o.get("product_key"), ""),
                    "plan": plans.summary(o)["label"], "subscription_status": plans.subscription(o).get("status", "active"), "status": o.get("platform_status") or "active",
                    "locked": bool(o.get("platform_locked")), "users": len(staff), "last_activity": max((u.get("last_login_at") or "" for u in users), default="")})
    return out


@router.get("/orgs/{oid}")
async def get_org(oid: str, m: dict = Depends(admin)):
    o = await _org(oid)
    defs = {d["id"]: d for d in await db.module_defs.find({}, {"_id": 0}).to_list(100)}
    return {"org": {k: o.get(k) for k in ("id", "name", "city", "product_key", "modules", "is_demo", "created_at", "section_overrides", "feature_overrides")},
            "status": o.get("platform_status") or "active", "locked": bool(o.get("platform_locked")), "plan": plans.summary(o),
            "sections": pc.section_origins(o), "features": pc.feature_origins(o),
            "modules": [{"key": k, "label": (defs.get(k) or {}).get("name", k), "active": k in (o.get("modules") or [])} for k in MODULE_IDS],
            "products": await products(), "journal": await db.platform_audit.find({"org_id": oid}, {"_id": 0}).sort("at", -1).to_list(30)}


class ConfigIn(_M):
    modules: List[str] = Field([], max_length=20)
    sections_added: List[str] = Field([], max_length=60)
    sections_removed: List[str] = Field([], max_length=60)
    features_removed: List[str] = Field([], max_length=60)
    confirm: bool = False


def _cfg(body: ConfigIn) -> dict:
    bad = [x for x in body.modules if x not in MODULE_IDS] + [x for x in body.sections_added + body.sections_removed if x not in pc.ALL_SECTIONS] + [x for x in body.features_removed if x not in pc.FEATURES]
    if bad:
        raise HTTPException(400, f"Valeurs inconnues : {', '.join(bad)}")
    added, removed = set(body.sections_added), set(body.sections_removed)
    return {"modules": sorted(set(body.modules)), "section_overrides": {"added": sorted(added - removed), "removed": sorted(removed)},
            "feature_overrides": {"removed": sorted(set(body.features_removed))}}


def _guard(o: dict) -> None:
    if o.get("platform_locked"):
        raise HTTPException(409, "Société verrouillée : configuration en lecture seule dans la console (déverrouiller d'abord)")


async def _write_config(m: dict, o: dict, cfg: dict, label: str) -> dict:
    d = pc.diff(o, cfg)
    await db.orgs.update_one({"id": o["id"]}, {"$set": {**cfg, "updated_at": now_iso()}})
    detail = "; ".join(f"{k} : {', '.join(v)}" for k, v in d.items() if isinstance(v, list) and v)
    await journal(m, "org_config", o.get("name", ""), f"{label}. {detail}", o["id"])
    return d


@router.put("/orgs/{oid}/config")
async def put_config(oid: str, body: ConfigIn, m: dict = Depends(admin)):
    """Sans « confirm » : aperçu des changements. Avec : enregistré. Aucune donnée n'est supprimée (désactiver masque)."""
    o = await _org(oid)
    _guard(o)
    cfg = _cfg(body)
    if not body.confirm:
        return {"preview": pc.diff(o, cfg)}
    return {"saved": True, "diff": await _write_config(m, o, cfg, "Modules et options modifiés")}


class ProductPick(_M):
    product_key: str
    confirm: bool = False


@router.post("/orgs/{oid}/product")
async def set_product(oid: str, body: ProductPick, m: dict = Depends(admin)):
    o = await _org(oid)
    _guard(o)
    p = await product(body.product_key)
    cfg = pc.config_from_product(p)
    if not body.confirm:
        return {"preview": pc.diff(o, cfg)}
    return {"saved": True, "diff": await _write_config(m, o, cfg, f"Logiciel métier « {p['name']} » appliqué")}


class StatusIn(_M):
    status: Literal["active", "suspended"]


@router.post("/orgs/{oid}/status")
async def set_status(oid: str, body: StatusIn, m: dict = Depends(admin)):
    o = await _org(oid)
    _guard(o)
    await db.orgs.update_one({"id": oid}, {"$set": {"platform_status": body.status}})
    await journal(m, "org_status", o.get("name", ""), body.status, oid)
    return {"ok": True}


class LockIn(_M):
    locked: bool


@router.post("/orgs/{oid}/lock")
async def set_lock(oid: str, body: LockIn, m: dict = Depends(admin)):
    o = await _org(oid)
    await db.orgs.update_one({"id": oid}, {"$set": {"platform_locked": body.locked}})
    await journal(m, "org_lock", o.get("name", ""), "verrouillée" if body.locked else "déverrouillée", oid)
    return {"ok": True}


# ---------------------------------------------------------------------------------------------
# Accès support et démos
# ---------------------------------------------------------------------------------------------
class EnterIn(_M):
    org_id: str


@router.post("/support/enter")
async def enter(body: EnterIn, m: dict = Depends(admin)):
    o = await _org(body.org_id)
    await db.users.update_one({"user_id": m["user_id"]}, {"$set": {"support_org_id": o["id"], "support_since": now_iso()}})
    await journal(m, "support_enter", o.get("name", ""), "", o["id"])
    with tenants.org_scope(o["id"]):
        await audit(o["id"], {"user_id": m["user_id"], "name": f"{m.get('name') or m.get('email')} (support éditeur)", "role": "admin"}, "platform_support_access", o.get("name", ""))
    return {"ok": True, "org": {"id": o["id"], "name": o.get("name")}}


@router.post("/support/exit")
async def leave(m: dict = Depends(admin)):
    if m.get("support_org_id"):
        await journal(m, "support_exit", "", "", m["support_org_id"])
    await db.users.update_one({"user_id": m["user_id"]}, {"$unset": {"support_org_id": "", "support_since": ""}})
    return {"ok": True}


@router.get("/support/orgs")
async def my_orgs(m: dict = Depends(admin)):
    """Sociétés proposées dans le sélecteur de l'en-tête : la sienne, puis toutes (accès support)."""
    rows = await db.orgs.find({}, {"_id": 0, "id": 1, "name": 1, "is_demo": 1, "product_key": 1}).sort("name", 1).to_list(5000)
    return {"home_org_id": m.get("org_id"), "current": m.get("support_org_id") or m.get("org_id"), "orgs": rows}


class DemoIn(_M):
    product_key: str
    name: str = Field("", max_length=80)


@router.post("/demos", status_code=201)
async def create_demo(body: DemoIn, m: dict = Depends(admin)):
    """Société de démonstration vide pour un logiciel métier, exclue de la facturation ; l'éditeur y entre directement."""
    p = await product(body.product_key)
    org = {"id": new_id(), "name": body.name or f"Démo — {p['name']}", "slug": new_id(), "city": "", "default_vat": 20, "deposit_percent": 30,
           "quote_prefix": "DEV", "invoice_prefix": "FAC", "created_at": now_iso(), "is_demo": True,
           "subscription": {"plan": "enterprise", "status": "active", "demo": True}, **pc.config_from_product(p)}
    await db.orgs.insert_one({**org})
    import server
    await tenants.provision(org["id"], server.INDEXES)
    await journal(m, "demo_create", org["name"], p["name"], org["id"])
    await enter(EnterIn(org_id=org["id"]), m)
    return {"id": org["id"], "name": org["name"]}


@router.get("/catalog")
async def catalog(m: dict = Depends(admin)):
    defs = {d["id"]: d for d in await db.module_defs.find({}, {"_id": 0}).to_list(100)}
    return {"sections": [{"key": k, "label": pc.SECTION_LABELS[k]} for k in pc.ALL_SECTIONS],
            "modules": [{"key": k, "label": (defs.get(k) or {}).get("name", k)} for k in MODULE_IDS],
            "features": [{"key": k, **{x: f[x] for x in ("label", "group", "requires")}} for k, f in pc.FEATURES.items()],
            "plans": {k: {"label": v["label"], "sections": sorted(v["sections"])} for k, v in plans.PLANS.items()}}


@router.get("/journal")
async def get_journal(limit: int = 200, m: dict = Depends(admin)):
    return await db.platform_audit.find({}, {"_id": 0}).sort("at", -1).to_list(min(max(limit, 1), 1000))


