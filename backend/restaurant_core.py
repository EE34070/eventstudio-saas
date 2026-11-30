"""Module métier Restaurant : moteur de calcul, sans accès base (fonctions pures, testables).

Taxes par pays, frais propres au restaurant, minimum de dépense, estimation, politique d'annulation,
ratios de brigade, coût matière des fiches techniques, liste de production, contrôle allergènes,
disponibilité des espaces (espaces combinés et privatisation totale).
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone

MODULE = "restaurant"

# ---------------------------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------------------------
# 14 allergènes à déclaration obligatoire (règlement UE n° 1169/2011, dit INCO, annexe II).
ALLERGENS = [
    ("gluten", "Céréales contenant du gluten", "Gluten"), ("crustaces", "Crustacés", "Crustaceans"), ("oeufs", "Œufs", "Eggs"),
    ("poissons", "Poissons", "Fish"), ("arachides", "Arachides", "Peanuts"), ("soja", "Soja", "Soy"), ("lait", "Lait", "Milk"),
    ("fruits_a_coque", "Fruits à coque", "Tree nuts"), ("celeri", "Céleri", "Celery"), ("moutarde", "Moutarde", "Mustard"),
    ("sesame", "Graines de sésame", "Sesame"), ("sulfites", "Anhydride sulfureux et sulfites", "Sulphites"), ("lupin", "Lupin", "Lupin"),
    ("mollusques", "Mollusques", "Molluscs")]
ALLERGEN_KEYS = [a[0] for a in ALLERGENS]
# Mots d'une allergie déclarée librement (« allergie noix », « sans gluten »…) -> allergène INCO.
ALLERGEN_WORDS = {
    "gluten": r"gluten|bl[ée]|c[ée]liaq|seigle|orge|avoine|[ée]peautre|wheat", "crustaces": r"crustac|crevette|homard|langouste|crabe|shrimp|lobster",
    "oeufs": r"oeuf|œuf|egg", "poissons": r"poisson|fish|saumon|thon", "arachides": r"arachide|cacahu[eè]te|peanut",
    "soja": r"soja|soy", "lait": r"lait|lactose|laitier|dairy|milk|fromage|beurre|cr[eè]me",
    "fruits_a_coque": r"fruits? [àa] coque|noix|noisette|amande|pistache|cajou|p[ée]can|macadamia|nut", "celeri": r"c[ée]leri|celery",
    "moutarde": r"moutarde|mustard", "sesame": r"s[ée]same", "sulfites": r"sulfite", "lupin": r"lupin",
    "mollusques": r"mollusque|hu[iî]tre|moule|calamar|poulpe|seiche|escargot|mollusc|oyster|mussel"}
DIETS = [("vegetarien", "Végétarien"), ("vegan", "Végan"), ("sans_gluten", "Sans gluten"), ("sans_lactose", "Sans lactose"),
         ("halal", "Halal"), ("casher", "Casher"), ("sans_porc", "Sans porc"), ("pescetarien", "Pescétarien")]
DIET_KEYS = [d[0] for d in DIETS]
DISH_CATEGORIES = ["amuse_bouche", "entree", "plat", "fromage", "dessert", "piece_cocktail", "boisson", "accompagnement", "autre"]
SPACE_KINDS = ["room", "terrace", "garden", "rooftop", "bar", "whole_venue", "guest_room_block"]
LAYOUTS = ["seated", "banquet", "standing", "theatre", "u_shape"]
LAYOUT_LABELS = {"seated": "Assis", "banquet": "Banquet", "standing": "Cocktail debout", "theatre": "Théâtre", "u_shape": "En U"}
SLOTS = ["midi", "soir", "journee", "brunch"]
SLOT_TIMES = {"midi": ("12:00", "15:00"), "soir": ("19:00", "23:30"), "journee": ("09:00", "18:00"), "brunch": ("11:00", "15:00")}
EVENT_TYPES = ["Anniversaire", "Séminaire", "Journée d'étude", "Déjeuner d'affaires", "Mariage", "Cocktail", "Soirée d'entreprise", "Soirée privée", "Autre"]
TAX_CATEGORIES = ["food", "soft_drink", "alcohol", "room_hire", "service", "fee"]
FEE_KINDS = ["corkage", "cake", "late_hour", "cloakroom", "cleaning", "other"]
FEE_UNITS = ["bottle", "person", "hour", "flat"]
EXTRA_UNITS = ["person", "flat", "hour", "bottle"]
STAFF_ROLES = ["chef", "second", "commis", "patissier", "plongeur", "maitre_hotel", "chef_de_rang", "serveur", "barman", "runner", "vestiaire"]
STAFF_LABELS = {"chef": "Chef", "second": "Second de cuisine", "commis": "Commis", "patissier": "Pâtissier", "plongeur": "Plongeur", "maitre_hotel": "Maître d'hôtel",
                "chef_de_rang": "Chef de rang", "serveur": "Serveur", "barman": "Barman", "runner": "Runner", "vestiaire": "Vestiaire"}
# Couverts (ou invités) par personne affectée, par type de service. 0 = poste non requis.
DEFAULT_RATIOS = {
    "seated": {"serveur": 15, "commis": 30, "barman": 50, "plongeur": 60, "maitre_hotel": 80},
    "banquet": {"serveur": 20, "commis": 30, "barman": 50, "plongeur": 60, "maitre_hotel": 100},
    "standing": {"serveur": 25, "commis": 40, "barman": 50, "plongeur": 80, "maitre_hotel": 120},
}

# Profils fiscaux : aucun taux en dur dans les routes. Les sociétés peuvent surcharger les taux (rs_settings.tax_overrides).
# France : à valider avec l'expert-comptable (taux usuels de la restauration sur place).
# Québec : TPS 5 % + TVQ 9,975 % calculées chacune sur le prix hors taxes (14,975 % au total).
TAX_PROFILES = {
    "FR": {"label": "France (TVA)", "currency": "EUR", "components": [{"key": "tva", "label": "TVA"}],
           "rates": {"food": {"tva": 10.0}, "soft_drink": {"tva": 10.0}, "alcohol": {"tva": 20.0}, "room_hire": {"tva": 20.0}, "service": {"tva": 20.0}, "fee": {"tva": 20.0}},
           "service_charge_taxable": True, "legal_mentions": "Prix nets, service compris sauf mention contraire."},
    "CA-QC": {"label": "Québec (TPS + TVQ)", "currency": "CAD", "components": [{"key": "tps", "label": "TPS"}, {"key": "tvq", "label": "TVQ"}],
              "rates": {c: {"tps": 5.0, "tvq": 9.975} for c in TAX_CATEGORIES}, "service_charge_taxable": False,
              "legal_mentions": "Numéros de TPS et de TVQ à indiquer sur la facture."},
}
CURRENCY_SYMBOL = {"EUR": "€", "CAD": "$"}

DEFAULT_CANCELLATION = {"tiers": [{"days_before": 30, "retain_pct": 0}, {"days_before": 15, "retain_pct": 50}, {"days_before": 0, "retain_pct": 100}],
                        "late_hours": 72, "late_due_pct": 100}

REMINDER_KINDS = {
    "option_expiry": ("Option : rappel avant expiration", [-1]),
    "quote_unsigned": ("Devis envoyé non signé", [3, 7]),
    "deposit_unpaid": ("Acompte non payé après signature", [2, 5]),
    "final_count": ("Nombre définitif et allergies", [-10, -7]),
    "preorder": ("Pré-commande : invités sans réponse", [-10, -5]),
    "balance": ("Solde avant l'échéance", [-3]),
    "after_event": ("Remerciement et questionnaire de satisfaction", [1]),
}


def r2(x: float) -> float:
    return round((x or 0) + 1e-9, 2)


def money(x: float, currency: str = "EUR") -> str:
    s = f"{r2(x):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} {CURRENCY_SYMBOL.get(currency, currency)}"


# ---------------------------------------------------------------------------------------------
# Taxes
# ---------------------------------------------------------------------------------------------
def tax_profile(key: str, overrides: dict | None = None) -> dict:
    base = TAX_PROFILES.get(key) or TAX_PROFILES["FR"]
    p = {**base, "key": key if key in TAX_PROFILES else "FR", "rates": {c: dict(v) for c, v in base["rates"].items()}}
    for cat, comps in ((overrides or {}).get(p["key"]) or {}).items():
        if cat in p["rates"]:
            p["rates"][cat].update({k: float(v) for k, v in comps.items() if k in p["rates"][cat]})
    return p


def rate_of(profile: dict, category: str) -> float:
    """Taux global (somme des composantes) d'une catégorie fiscale : c'est le taux porté par la ligne de devis."""
    return r2(sum((profile["rates"].get(category) or profile["rates"]["food"]).values()) * 1000) / 1000


def tax_breakdown(lines: list, profile: dict) -> list:
    """Détail par composante (TVA 10 %, TVA 20 %, TPS, TVQ…) d'un ensemble de lignes {ht, tax_category}."""
    out: dict = {}
    labels = {c["key"]: c["label"] for c in profile["components"]}
    for l in lines:
        for comp, rate in (profile["rates"].get(l.get("tax_category") or "food") or {}).items():
            k = (comp, rate)
            o = out.setdefault(k, {"component": comp, "label": f"{labels.get(comp, comp.upper())} {rate:g} %", "rate": rate, "base_ht": 0.0, "amount": 0.0})
            o["base_ht"] += l["ht"]
            o["amount"] += l["ht"] * rate / 100
    return [{**o, "base_ht": r2(o["base_ht"]), "amount": r2(o["amount"])} for o in sorted(out.values(), key=lambda o: (o["component"], o["rate"]))]


# ---------------------------------------------------------------------------------------------
# Espaces, créneaux, prix
# ---------------------------------------------------------------------------------------------
def weekday(day: str) -> int:
    return datetime.strptime(day[:10], "%Y-%m-%d").weekday()


def slot_rule(space: dict, day: str | None, slot: str | None) -> dict:
    """Conditions commerciales applicables : la règle de créneau la plus précise (créneau + jour) l'emporte sur les conditions par défaut."""
    base = dict(space.get("pricing") or {})
    best, score = None, -1
    for r in space.get("slot_rules") or []:
        if r.get("slot") not in (slot, "all", None, ""):
            continue
        days = r.get("weekdays") or []
        if days and (not day or weekday(day) not in days):
            continue
        s = (1 if r.get("slot") == slot else 0) + (2 if days else 0)
        if s > score:
            best, score = r, s
    if best:
        base.update({k: v for k, v in best.items() if k not in ("slot", "weekdays", "id") and v not in (None, "")})
    return base


def capacity(space: dict, layout: str) -> int:
    return int((space.get("capacities") or {}).get(layout) or 0)


def combined_capacity(spaces: list, layout: str) -> int:
    return sum(capacity(s, layout) for s in spaces)


def expand_spaces(space_ids: list, all_spaces: list) -> set:
    """Une privatisation totale occupe tous les espaces de l'établissement ; tout espace occupé bloque la privatisation totale."""
    by_id = {s["id"]: s for s in all_spaces}
    out = set(space_ids)
    for sid in space_ids:
        s = by_id.get(sid)
        if not s:
            continue
        same = [x["id"] for x in all_spaces if x.get("establishment_id") == s.get("establishment_id") and x.get("kind") != "guest_room_block"]
        if s.get("kind") == "whole_venue":
            out |= set(same)
        else:
            out |= {x["id"] for x in all_spaces if x["id"] in same and x.get("kind") == "whole_venue"}
    return out


def _minutes(t: str) -> int:
    h, m = (t or "00:00").split(":")[:2]
    return int(h) * 60 + int(m)


def overlaps(a: dict, b: dict) -> bool:
    if a["date"] != b["date"]:
        return False
    a1, a2 = _minutes(a.get("start") or "00:00"), _minutes(a.get("end") or "23:59")
    b1, b2 = _minutes(b.get("start") or "00:00"), _minutes(b.get("end") or "23:59")
    a2 += 1440 if a2 <= a1 else 0
    b2 += 1440 if b2 <= b1 else 0
    return a1 < b2 and b1 < a2


def conflicts(want: dict, bookings: list, all_spaces: list, exclude_event: str | None = None) -> list:
    """Réservations (option, confirmée, bloquée) en conflit avec la demande {space_ids, date, start, end}."""
    mine = expand_spaces(want["space_ids"], all_spaces)
    out = []
    for b in bookings:
        if b.get("status") not in ("option", "confirmed", "blocked") or (exclude_event and b.get("event_id") == exclude_event):
            continue
        if overlaps(want, b) and mine & expand_spaces(b.get("space_ids") or [], all_spaces):
            out.append(b)
    return out


def closed(establishment: dict, day: str) -> bool:
    if day in (establishment.get("closures") or []):
        return True
    return weekday(day) in (establishment.get("closed_weekdays") or [])


# ---------------------------------------------------------------------------------------------
# Lignes d'un événement (estimation, devis)
# ---------------------------------------------------------------------------------------------
def _ln(label: str, qty: float, unit_price: float, cat: str, profile: dict, kind: str, ref: str = "", description: str = "", unit: str = "") -> dict:
    qty = float(qty or 0)
    return {"label": label, "description": description, "qty": qty, "unit_price": r2(unit_price), "tax_category": cat, "vat": rate_of(profile, cat),
            "ht": r2(qty * unit_price), "kind": kind, "ref": ref, "unit": unit}


def _qty(unit: str, covers: int, hours: float = 0, bottles: int = 0) -> float:
    return {"person": covers, "hour": hours, "bottle": bottles}.get(unit, 1)


def name_of(doc: dict, lang: str = "fr") -> str:
    n = doc.get("name")
    if isinstance(n, dict):
        return n.get(lang[:2]) or n.get("fr") or n.get("en") or ""
    return n or ""


def event_lines(block: dict, ctx: dict, profile: dict, lang: str = "fr") -> dict:
    """Calcule les lignes d'un événement au restaurant.

    block : {space_ids, slot, date, layout, covers, package_id, menus:[{menu_id, qty?}], extras:[{extra_id, qty?}],
             corkage_bottles, cake_brought, late_hours, cloakroom}
    ctx   : {spaces:[...], menus:{id: menu}, extras:{id: extra}, packages:{id: pkg}, fees:[rules], service_charge:{...}}
    """
    covers = int(block.get("covers") or 0)
    spaces = [s for s in ctx.get("spaces") or [] if s["id"] in (block.get("space_ids") or [])]
    lines, notes = [], []
    pkg = (ctx.get("packages") or {}).get(block.get("package_id") or "")
    hire_included = bool(pkg and pkg.get("includes_space"))
    # 1. Privatisation des espaces
    min_spend = 0.0
    for s in spaces:
        rule = slot_rule(s, block.get("date"), block.get("slot"))
        mode, price = rule.get("hire_mode") or "none", float(rule.get("hire_price") or 0)
        if not hire_included and mode != "none" and price:
            hours = float(block.get("hours") or 0) or (_minutes(SLOT_TIMES.get(block.get("slot") or "soir", ("19:00", "23:30"))[1]) - _minutes(SLOT_TIMES.get(block.get("slot") or "soir", ("19:00", "23:30"))[0])) / 60
            q = hours if mode == "hourly" else 1
            lines.append(_ln(f"Privatisation — {name_of(s, lang)}", q, price, "room_hire", profile, "space", s["id"], unit="heure" if mode == "hourly" else "forfait"))
        ms_mode, ms = rule.get("min_spend_mode") or "none", float(rule.get("min_spend") or 0)
        min_spend += ms * covers if ms_mode == "per_cover" else ms if ms_mode == "amount" else 0
        mc = int(rule.get("min_covers") or 0)
        if mc and covers and covers < mc:
            notes.append(f"{name_of(s, lang)} : minimum {mc} couverts")
    # 2. Formule
    if pkg:
        split = pkg.get("tax_split") or [{"category": "food", "pct": 100}]
        total = float(pkg.get("price") or 0) * (covers if pkg.get("pricing", "per_person") == "per_person" else 1)
        q = covers if pkg.get("pricing", "per_person") == "per_person" else 1
        for part in split:
            share = float(part.get("pct") or 0) / 100
            if share <= 0:
                continue
            lbl = name_of(pkg, lang) + ("" if len(split) == 1 else f" — part {CATEGORY_LABELS.get(part['category'], part['category'])}")
            lines.append(_ln(lbl, q, (total / q if q else 0) * share, part["category"], profile, "package", pkg["id"], description=pkg.get("visible_content", {}).get(lang[:2], "") if isinstance(pkg.get("visible_content"), dict) else "",
                             unit="pers." if pkg.get("pricing", "per_person") == "per_person" else "forfait"))
    # 3. Menus
    for m in block.get("menus") or []:
        menu = (ctx.get("menus") or {}).get(m.get("menu_id"))
        if not menu:
            continue
        q = int(m.get("qty") or 0) or covers
        lines.append(_ln(f"Menu {name_of(menu, lang)}", q, float(menu.get("price") or 0), menu.get("tax_category") or "food", profile, "menu", menu["id"], unit="pers."))
    # 4. Forfaits boissons et options
    for x in block.get("extras") or []:
        ex = (ctx.get("extras") or {}).get(x.get("extra_id"))
        if not ex:
            continue
        q = float(x.get("qty") or 0) or _qty(ex.get("unit") or "person", covers, float(block.get("hours") or 0))
        lines.append(_ln(name_of(ex, lang), q, float(ex.get("price") or 0), ex.get("tax_category") or "food", profile, ex.get("kind") or "option", ex["id"], unit=ex.get("unit") or ""))
    # 5. Frais propres au restaurant (déclenchés par l'événement)
    for f in ctx.get("fees") or []:
        if not f.get("auto", True):
            continue
        k, unit, amt = f.get("kind"), f.get("unit") or "flat", float(f.get("amount") or 0)
        q = 0.0
        if k == "corkage":
            q = float(block.get("corkage_bottles") or 0)
        elif k == "cake":
            q = (covers if unit == "person" else 1) if block.get("cake_brought") else 0
        elif k == "late_hour":
            q = float(block.get("late_hours") or 0)
        elif k == "cloakroom":
            q = (covers if unit == "person" else 1) if block.get("cloakroom") else 0
        elif k in ("cleaning", "other"):
            q = covers if unit == "person" else 1
        if q and amt:
            lines.append(_ln(f.get("label") or FEE_LABELS.get(k, k), q, amt, f.get("tax_category") or "fee", profile, "fee", f.get("id", ""), unit=unit))
    # 6. Complément minimum de dépense (base : restauration et boissons HT)
    fnb = sum(l["ht"] for l in lines if l["tax_category"] in ("food", "soft_drink", "alcohol"))
    complement = r2(max(0.0, min_spend - fnb))
    if complement > 0:
        lines.append(_ln("Complément minimum de dépense", 1, complement, "food", profile, "min_spend", description=f"Minimum de dépense : {money(min_spend, profile.get('currency', 'EUR'))} HT"))
    # 7. Frais de service
    sc = ctx.get("service_charge") or {}
    service = 0.0
    if sc.get("mode") in ("percent", "flat") and float(sc.get("value") or 0):
        base_ht = sum(l["ht"] for l in lines)
        service = r2(base_ht * float(sc["value"]) / 100) if sc["mode"] == "percent" else r2(float(sc["value"]))
        taxable = sc.get("taxable", profile.get("service_charge_taxable", False))
        if taxable:
            lines.append(_ln(sc.get("label") or "Frais de service", 1, service, "service", profile, "service_charge"))
            service = 0.0
    taxes = tax_breakdown(lines, profile)
    ht = r2(sum(l["ht"] for l in lines))
    tax = r2(sum(t["amount"] for t in taxes))
    ttc = r2(ht + tax + service)
    return {"lines": lines, "taxes": taxes, "total_ht": ht, "total_tax": tax, "service_charge_untaxed": service, "total_ttc": ttc,
            "min_spend": r2(min_spend), "fnb_ht": r2(fnb), "min_spend_complement": complement, "notes": notes, "currency": profile.get("currency", "EUR")}


CATEGORY_LABELS = {"food": "restauration", "soft_drink": "boissons sans alcool", "alcohol": "boissons alcoolisées", "room_hire": "salle", "service": "service", "fee": "frais"}
FEE_LABELS = {"corkage": "Droit de bouchon", "cake": "Droit de gâteau", "late_hour": "Heure tardive", "cloakroom": "Vestiaire", "cleaning": "Ménage", "other": "Frais"}


def estimate_range(calc: dict) -> dict:
    """Fourchette affichée au public : « à partir de » = total calculé, arrondi à la dizaine inférieure."""
    ttc = calc["total_ttc"]
    return {"from_ttc": math.floor(ttc / 10) * 10 if ttc >= 10 else r2(ttc), "currency": calc["currency"]}


# ---------------------------------------------------------------------------------------------
# Annulation
# ---------------------------------------------------------------------------------------------
def days_before(event_day: str, when: datetime | None = None) -> float:
    when = when or datetime.now(timezone.utc)
    ev = datetime.strptime(event_day[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return (ev - when).total_seconds() / 86400


def cancellation(policy: dict | None, event_day: str, paid: float, total_ttc: float, guaranteed_ttc: float | None = None, when: datetime | None = None) -> dict:
    """Somme retenue et remboursement selon la date d'annulation.

    paid : montant déjà encaissé (acompte…). Retenue = % de l'acompte selon le palier ; sous `late_hours`,
    `late_due_pct` du montant garanti est dû (le surplus éventuel au-delà de l'encaissé est à facturer).
    """
    p = policy or DEFAULT_CANCELLATION
    d = days_before(event_day, when)
    tiers = sorted(p.get("tiers") or DEFAULT_CANCELLATION["tiers"], key=lambda t: -float(t["days_before"]))
    pct = 100.0
    tier = None
    for t in tiers:
        if d >= float(t["days_before"]):
            pct, tier = float(t["retain_pct"]), t
            break
    retained = r2(paid * pct / 100)
    extra_due = 0.0
    late = d * 24 < float(p.get("late_hours") or 0)
    if late:
        due = r2((guaranteed_ttc if guaranteed_ttc is not None else total_ttc) * float(p.get("late_due_pct") or 100) / 100)
        retained = min(paid, due)
        extra_due = r2(max(0.0, due - paid))
    return {"days_before": round(d, 1), "tier": tier, "late": late, "retain_pct": pct if not late else None, "retained": r2(retained),
            "refund": r2(max(0.0, paid - retained)), "extra_due": extra_due, "paid": r2(paid)}


def policy_text(p: dict | None, lang: str = "fr") -> str:
    p = p or DEFAULT_CANCELLATION
    parts = []
    for t in sorted(p.get("tiers") or [], key=lambda t: -float(t["days_before"])):
        d, pct = int(t["days_before"]), float(t["retain_pct"])
        if lang.startswith("en"):
            parts.append(f"{'more than ' + str(d) + ' days' if d else 'less than that'} before the event: {100 - pct:g}% of the deposit refunded")
        else:
            parts.append(f"{'plus de ' + str(d) + ' jours' if d else 'en deçà'} avant l'événement : {100 - pct:g} % de l'acompte remboursé")
    if p.get("late_hours"):
        h = int(p["late_hours"])
        parts.append(f"less than {h} hours before: {float(p.get('late_due_pct') or 100):g}% of the guaranteed amount is due" if lang.startswith("en")
                     else f"moins de {h} h avant : {float(p.get('late_due_pct') or 100):g} % du montant garanti est dû")
    return " ; ".join(parts) + "."


# ---------------------------------------------------------------------------------------------
# Brigade
# ---------------------------------------------------------------------------------------------
def service_type(layout: str) -> str:
    return "standing" if layout == "standing" else "banquet" if layout == "banquet" else "seated"


def staff_needs(covers: int, layout: str, ratios: dict | None = None) -> list:
    r = (ratios or DEFAULT_RATIOS).get(service_type(layout)) or DEFAULT_RATIOS[service_type(layout)]
    out = []
    for role, per in r.items():
        per = float(per or 0)
        if per <= 0 or covers <= 0:
            continue
        n = math.ceil(covers / per)
        if role in ("maitre_hotel",) and covers < per / 2:
            continue
        out.append({"role": role, "label": STAFF_LABELS.get(role, role), "count": n, "ratio": per})
    if covers > 0:
        out.insert(0, {"role": "chef", "label": STAFF_LABELS["chef"], "count": 1, "ratio": 0})
    return out


# ---------------------------------------------------------------------------------------------
# Fiches techniques, coûts, production
# ---------------------------------------------------------------------------------------------
UNIT_BASE = {"g": ("kg", 0.001), "kg": ("kg", 1), "mg": ("kg", 1e-6), "ml": ("l", 0.001), "cl": ("l", 0.01), "l": ("l", 1),
             "piece": ("piece", 1), "pièce": ("piece", 1), "pc": ("piece", 1), "botte": ("botte", 1), "u": ("piece", 1)}


def to_unit(qty: float, unit: str, target: str) -> float | None:
    a, b = UNIT_BASE.get((unit or "").lower()), UNIT_BASE.get((target or "").lower())
    if not a or not b or a[0] != b[0]:
        return qty if (unit or "").lower() == (target or "").lower() else None
    return qty * a[1] / b[1]


class CostError(ValueError):
    pass


def recipe_cost(recipe: dict, ingredients: dict, recipes: dict, depth: int = 0) -> dict:
    """Coût matière total et par portion, allergènes déduits. ingredients/recipes indexés par id."""
    if depth > 6:
        raise CostError("Sous-recettes imbriquées trop profondément (boucle ?)")
    total, allergens, missing, detail = 0.0, set(), [], []
    for l in recipe.get("lines") or []:
        qty = float(l.get("qty") or 0)
        if l.get("sub_recipe_id"):
            sub = recipes.get(l["sub_recipe_id"])
            if not sub:
                missing.append(l["sub_recipe_id"])
                continue
            sc = recipe_cost(sub, ingredients, recipes, depth + 1)
            c = sc["per_portion"] * qty
            allergens |= set(sc["allergens"])
            detail.append({"label": sub.get("name", "Sous-recette"), "cost": r2(c)})
        else:
            ing = ingredients.get(l.get("ingredient_id"))
            if not ing:
                missing.append(l.get("ingredient_id"))
                continue
            q = to_unit(qty, l.get("unit") or ing.get("unit"), ing.get("unit"))
            if q is None:
                raise CostError(f"Unité incompatible pour {ing.get('name')} : {l.get('unit')} / {ing.get('unit')}")
            y = max(1.0, float(ing.get("yield_pct") or 100)) / 100
            c = q / y * float(ing.get("purchase_price") or 0)
            allergens |= set(ing.get("allergens") or [])
            detail.append({"label": ing.get("name", ""), "cost": r2(c)})
        total += c
    portions = max(1.0, float(recipe.get("portions") or 1))
    return {"total": r2(total), "per_portion": r2(total / portions), "allergens": sorted(allergens), "missing": missing, "detail": detail}


def ratio(cost: float, price_ht: float) -> float | None:
    return round(cost / price_ht * 100, 1) if price_ht else None


def menu_cost(menu: dict, dishes: dict, costs: dict) -> float:
    """Coût par personne d'un menu : pour un service « au choix », moyenne des plats proposés."""
    total = 0.0
    for c in menu.get("courses") or []:
        vals = [costs.get((dishes.get(d) or {}).get("recipe_id") or "", 0.0) for d in c.get("dish_ids") or [] if d in dishes]
        if vals:
            n = max(1, int(c.get("choice_count") or 1))
            total += sum(vals) / len(vals) * min(n, len(vals)) if n > 1 else sum(vals) / len(vals)
    return r2(total)


def menu_derived(menu: dict, dishes: dict) -> dict:
    """Allergènes présents dans au moins un plat ; régimes respectés par TOUS les choix d'au moins une combinaison (approximation : intersection par service)."""
    allergens, diets = set(), None
    for c in menu.get("courses") or []:
        ds = [dishes[d] for d in c.get("dish_ids") or [] if d in dishes]
        for d in ds:
            allergens |= set(d.get("allergens") or [])
        course_diets = set().union(*[set(d.get("diets") or []) for d in ds]) if ds else set()
        diets = course_diets if diets is None else diets & course_diets
    return {"allergens": sorted(allergens), "diets": sorted(diets or [])}


def dish_counts(block: dict, menus: dict, preorders: list) -> dict:
    """Nombre de portions par plat : pré-commandes si elles existent, sinon répartition égale entre les choix."""
    counts: dict = {}
    if preorders:
        for p in preorders:
            for ch in p.get("choices") or []:
                if ch.get("dish_id"):
                    counts[ch["dish_id"]] = counts.get(ch["dish_id"], 0) + 1
        return counts
    covers = int(block.get("covers") or 0)
    for m in block.get("menus") or []:
        menu = menus.get(m.get("menu_id"))
        if not menu:
            continue
        q = int(m.get("qty") or 0) or covers
        for c in menu.get("courses") or []:
            ids = c.get("dish_ids") or []
            if not ids:
                continue
            per = math.ceil(q / len(ids))
            for d in ids:
                counts[d] = counts.get(d, 0) + per
    return counts


def production(counts: dict, dishes: dict, recipes: dict, ingredients: dict) -> dict:
    """Quantités d'ingrédients cumulées, sous-recettes déroulées, dans l'unité d'achat."""
    need: dict = {}
    without = []

    def add(recipe: dict, factor: float, depth: int = 0):
        if depth > 6:
            return
        for l in recipe.get("lines") or []:
            if l.get("sub_recipe_id"):
                sub = recipes.get(l["sub_recipe_id"])
                if sub:
                    add(sub, factor * float(l.get("qty") or 0) / max(1.0, float(sub.get("portions") or 1)), depth + 1)
                continue
            ing = ingredients.get(l.get("ingredient_id"))
            if not ing:
                continue
            q = to_unit(float(l.get("qty") or 0), l.get("unit") or ing.get("unit"), ing.get("unit"))
            if q is None:
                continue
            y = max(1.0, float(ing.get("yield_pct") or 100)) / 100
            need[ing["id"]] = need.get(ing["id"], 0.0) + q / y * factor

    for did, n in counts.items():
        d = dishes.get(did)
        rec = recipes.get((d or {}).get("recipe_id") or "")
        if not rec:
            if d:
                without.append({"dish_id": did, "name": name_of(d), "portions": n})
            continue
        add(rec, n / max(1.0, float(rec.get("portions") or 1)))
    by_supplier: dict = {}
    for iid, q in need.items():
        ing = ingredients[iid]
        sup = ing.get("supplier") or "Sans fournisseur"
        by_supplier.setdefault(sup, []).append({"ingredient_id": iid, "name": ing.get("name"), "unit": ing.get("unit"), "qty": round(q, 3),
                                                "cost": r2(q * float(ing.get("purchase_price") or 0))})
    groups = [{"supplier": k, "items": sorted(v, key=lambda x: x["name"] or ""), "total": r2(sum(i["cost"] for i in v))} for k, v in sorted(by_supplier.items())]
    return {"groups": groups, "dishes_without_recipe": without, "total_cost": r2(sum(g["total"] for g in groups))}


# ---------------------------------------------------------------------------------------------
# Allergènes
# ---------------------------------------------------------------------------------------------
def allergens_in(text: str) -> set:
    t = (text or "").lower()
    return {k for k, rx in ALLERGEN_WORDS.items() if re.search(rx, t)}


def allergy_alerts(block: dict, menus: dict, dishes: dict, preorders: list | None = None) -> list:
    """Allergies déclarées incompatibles avec les plats choisis, avec alternatives sans l'allergène dans le même service."""
    alerts = []
    declared = [(a.get("label") or "", a.get("allergens") or sorted(allergens_in(a.get("label") or "")), a.get("table") or "", a.get("count") or 1) for a in block.get("allergies") or []]
    for m in block.get("menus") or []:
        menu = menus.get(m.get("menu_id"))
        if not menu:
            continue
        for label, keys, table, count in declared:
            for c in menu.get("courses") or []:
                ds = [dishes[d] for d in c.get("dish_ids") or [] if d in dishes]
                bad = [d for d in ds if set(d.get("allergens") or []) & set(keys)]
                if not bad:
                    continue
                alt = [name_of(d) for d in ds if not set(d.get("allergens") or []) & set(keys)]
                if not alt:
                    alt = [name_of(d) for d in dishes.values() if d.get("category") == (bad[0].get("category")) and d.get("active", True) and not set(d.get("allergens") or []) & set(keys)][:3]
                for d in bad:
                    alerts.append({"scope": "event", "who": label + (f" (table {table})" if table else ""), "count": count, "dish": name_of(d), "course": name_of(c) if isinstance(c.get("name"), dict) else c.get("name", ""),
                                   "allergens": sorted(set(d.get("allergens") or []) & set(keys)), "alternatives": alt})
    for p in preorders or []:
        keys = set(p.get("allergens") or []) | allergens_in(" ".join(p.get("allergies") or []) if isinstance(p.get("allergies"), list) else p.get("allergies") or "")
        if not keys:
            continue
        for ch in p.get("choices") or []:
            d = dishes.get(ch.get("dish_id"))
            if d and set(d.get("allergens") or []) & keys:
                alerts.append({"scope": "guest", "who": p.get("guest_name", ""), "table": p.get("table", ""), "count": 1, "dish": name_of(d), "course": ch.get("course", ""),
                               "allergens": sorted(set(d.get("allergens") or []) & keys), "alternatives": []})
    return alerts


# ---------------------------------------------------------------------------------------------
# Relances
# ---------------------------------------------------------------------------------------------
def due_reminders(rules: dict, ev: dict, block: dict, quote: dict | None, today: date, deposit_paid: float, preorder_missing: int, survey_done: bool) -> list:
    """Relances à envoyer aujourd'hui (clé unique kind:offset), selon l'état de l'événement. Les conditions sont vérifiées à chaque passage."""
    out = []
    day = block.get("date")
    if not day:
        return out
    evd = datetime.strptime(day[:10], "%Y-%m-%d").date()
    status = ev.get("status")
    signed = bool(quote and quote.get("status") == "accepte")

    def rule(kind):
        r = (rules or {}).get(kind) or {}
        return r.get("enabled", True), [int(x) for x in (r.get("offsets") or REMINDER_KINDS[kind][1])]

    def push(kind, off, ref_day):
        on, offs = rule(kind)
        if on and off in offs and (today - ref_day).days == off:
            out.append({"kind": kind, "offset": off, "key": f"{kind}:{off}"})

    if status in ("annule", "perdu"):
        return out
    if block.get("option_expires_at") and block.get("booking_status") == "option":
        exp = datetime.fromisoformat(block["option_expires_at"][:10]).date()
        for off in rule("option_expiry")[1]:
            push("option_expiry", off, exp)
    if quote and quote.get("sent_at") and not signed and quote.get("status") not in ("refuse",):
        sent = datetime.fromisoformat(quote["sent_at"][:10]).date()
        for off in rule("quote_unsigned")[1]:
            push("quote_unsigned", off, sent)
    if signed and deposit_paid <= 0 and quote.get("deposit_percent", 0) > 0:
        acc = datetime.fromisoformat((quote.get("accepted_at") or quote.get("updated_at") or today.isoformat())[:10]).date()
        for off in rule("deposit_unpaid")[1]:
            push("deposit_unpaid", off, acc)
    if signed and not block.get("covers_guaranteed") and evd >= today:
        for off in rule("final_count")[1]:
            push("final_count", off, evd)
    if block.get("preorder_enabled") and preorder_missing > 0 and evd >= today:
        for off in rule("preorder")[1]:
            push("preorder", off, evd)
    if signed and evd >= today and quote.get("balance_due", 1) > 0 and deposit_paid > 0:
        for off in rule("balance")[1]:
            push("balance", off, evd)
    if evd < today and not survey_done:
        for off in rule("after_event")[1]:
            push("after_event", off, evd)
    return out


def plus_days(day: str, n: int) -> str:
    return (datetime.strptime(day[:10], "%Y-%m-%d") + timedelta(days=n)).strftime("%Y-%m-%d")
