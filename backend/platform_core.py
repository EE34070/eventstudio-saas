"""Console plateforme : EventStudio comme socle de plusieurs logiciels métier.

Trois couches décident de ce qu'une société voit, sans rien dupliquer :
  1. les RUBRIQUES (access_grid.MODULES : devis, stock, finance…)      -> offre (plans.py) + surcharges par société
  2. les MODULES MÉTIER (orgs.modules : dj, wedding_planner, restaurant…) -> cochés par société
  3. les OPTIONS (FEATURES ci-dessous : options du devis…)              -> actives si leur rubrique / module l'est,
                                                                          sauf retrait explicite par société

Un LOGICIEL MÉTIER (platform.products) est un modèle de ces trois couches. L'appliquer à une société écrit
`product_key`, `modules`, `section_overrides` et `feature_overrides` sur sa fiche ; modifier un logiciel ne change
aucune société tant que l'éditeur n'a pas cliqué « Appliquer aux sociétés ».

Une société sans logiciel métier ni surcharge (Exclusivity Events, Le Frenchie) garde exactement le calcul historique.
"""
from __future__ import annotations

import access_grid as ag
import plans

SECTION_LABELS = {k: fr for k, fr, _ in ag.MODULES}
ALL_SECTIONS = list(ag.KEYS)

# Options déclarées : clé -> (rubrique ou module métier requis, libellé, groupe)
# requires : "section:<clé>" (rubrique) ou "module:<clé>" (module métier) ou None (toujours disponible)
FEATURES: dict[str, dict] = {
    "quote.logistics": {"requires": "section:logistics", "label": "Logistique & équipe (trajets, main-d'œuvre, hébergement)", "group": "Devis"},
    "quote.logistics_dates": {"requires": "section:logistics", "label": "Dates de livraison et de retrait", "group": "Devis"},
    "quote.reuse": {"requires": "section:logistics", "label": "Réemploi du matériel déplacé entre espaces", "group": "Devis"},
    "quote.installation_sheet": {"requires": "section:stock", "label": "Fiche d'installation", "group": "Devis"},
    "quote.supplier_import": {"requires": "section:purchases", "label": "Import IA d'un devis prestataire", "group": "Devis"},
    "quote.dj": {"requires": "module:dj", "label": "Encadré DJ (affectation, conflits)", "group": "Devis"},
    "quote.section_templates": {"requires": None, "label": "Modèles de sections", "group": "Devis"},
    "quote.numbering": {"requires": None, "label": "Numérotation des lignes (1, 1.1…)", "group": "Devis"},
    "quote.price_display": {"requires": None, "label": "Choix de l'affichage des prix (détaillé, total, sans prix)", "group": "Devis"},
}

V = sorted(plans.VENTES)
OPS = sorted(plans.OPERATIONS)
LOGI_OFF = ["quote.logistics", "quote.logistics_dates", "quote.reuse", "quote.installation_sheet", "quote.dj"]

# Logiciels métier de départ (copiés en base au premier accès, puis modifiables depuis la console)
DEFAULT_PRODUCTS = [
    {"key": "wedding", "name": "EventStudio Wedding", "description": "Wedding planners : mariages, couples, partenaires, devis et facturation.", "color": "#B4643C", "icon": "heart",
     "sections": V + ["communication"], "modules": ["wedding_planner"], "removed_features": LOGI_OFF + ["quote.supplier_import"],
     "vocabulary": {"event": "Mariage", "events": "Mariages", "client": "Couple"}},
    {"key": "restaurant", "name": "EventStudio Restaurant", "description": "Restaurants : privatisations, groupes, séminaires, menus, brigade.", "color": "#7A3E2E", "icon": "utensils",
     "sections": V + ["staff", "purchases", "finance"], "modules": ["restaurant"], "removed_features": LOGI_OFF,
     "vocabulary": {"event": "Privatisation", "events": "Privatisations", "guests": "Couverts"}},
    {"key": "venue", "name": "EventStudio Réception", "description": "Lieux et salles de réception : espaces, options, mariages et séminaires.", "color": "#2F5D50", "icon": "building",
     "sections": V + ["staff", "purchases", "finance", "communication"], "modules": ["restaurant"], "removed_features": LOGI_OFF, "vocabulary": {}},
    {"key": "hotel", "name": "EventStudio Hôtel", "description": "Hôtels : séminaires, mariages, restaurant, blocs de chambres (à venir).", "color": "#1F3A5F", "icon": "hotel",
     "sections": V + ["staff", "purchases", "finance", "communication"], "modules": ["restaurant"], "removed_features": LOGI_OFF, "vocabulary": {}},
    {"key": "dj", "name": "EventStudio DJ", "description": "DJ et collectifs : prestations, musique, matériel, partenaires.", "color": "#3B2F7A", "icon": "disc",
     "sections": V + ["stock", "logistics", "vehicles", "staff", "music", "purchases"], "modules": ["dj"], "removed_features": [], "vocabulary": {}},
    {"key": "rental", "name": "EventStudio Location", "description": "Loueurs de mobilier et de décor : stock, logistique, livraisons.", "color": "#5A4A1F", "icon": "boxes",
     "sections": V + [s for s in OPS if s != "music"] + ["finance"], "modules": ["loueur_materiel"], "removed_features": ["quote.dj"], "vocabulary": {}},
    {"key": "sound_light", "name": "EventStudio Son & Lumière", "description": "Prestataires techniques : matériel, plans, logistique, techniciens.", "color": "#20434F", "icon": "sliders",
     "sections": V + OPS + ["finance"], "modules": ["son_lumiere"], "removed_features": [], "vocabulary": {}},
    {"key": "agency", "name": "EventStudio Agence", "description": "Agences événementielles : projets, prestataires, devis, finance.", "color": "#40304F", "icon": "briefcase",
     "sections": V + ["staff", "purchases", "finance", "communication"], "modules": ["agence", "wedding_planner"], "removed_features": ["quote.dj"], "vocabulary": {}},
]


def _req_ok(req: str | None, secs: set, mods: set) -> bool:
    if not req:
        return True
    kind, key = req.split(":", 1)
    return key in (secs if kind == "section" else mods)


def section_origins(org: dict) -> list:
    """Rubriques avec leur origine : offre, ajoutée, retirée, hors offre."""
    sub = plans.subscription(org)
    base = set(plans.plan_of(org)["sections"]) | set(sub.get("addons") or [])
    ov = org.get("section_overrides") or {}
    added, removed = set(ov.get("added") or []), set(ov.get("removed") or [])
    out = []
    for k in ALL_SECTIONS:
        if k in removed:
            origin, on = "removed", False
        elif k in added and k not in base:
            origin, on = "added", True
        elif k in base:
            origin, on = "plan", True
        else:
            origin, on = "not_in_plan", False
        out.append({"key": k, "label": SECTION_LABELS.get(k, k), "active": on, "origin": origin})
    return out


def features(org: dict) -> dict:
    """Options effectives de la société (lues par le frontend via /api/me)."""
    secs = plans.sections(org)
    mods = set(org.get("modules") or [])
    removed = set((org.get("feature_overrides") or {}).get("removed") or [])
    return {k: _req_ok(f["requires"], secs, mods) and k not in removed for k, f in FEATURES.items()}


def feature_origins(org: dict) -> list:
    secs = plans.sections(org)
    mods = set(org.get("modules") or [])
    removed = set((org.get("feature_overrides") or {}).get("removed") or [])
    out = []
    for k, f in FEATURES.items():
        dep = _req_ok(f["requires"], secs, mods)
        out.append({"key": k, "label": f["label"], "group": f["group"], "requires": f["requires"], "dependency_ok": dep,
                    "active": dep and k not in removed, "origin": "removed" if k in removed else ("dependency_off" if not dep else "default")})
    return out


def config_from_product(product: dict) -> dict:
    """Champs de la fiche société qu'écrit l'application d'un logiciel métier."""
    return {"product_key": product["key"], "modules": sorted(set(product.get("modules") or [])),
            "section_overrides": {"added": [], "removed": sorted(set(ALL_SECTIONS) - set(product.get("sections") or []))},
            "feature_overrides": {"removed": sorted(set(product.get("removed_features") or []) & set(FEATURES))}}


def diff(org: dict, new_cfg: dict) -> dict:
    """Ce qui change pour la société : rubriques, modules métier et options qui apparaissent ou disparaissent."""
    after = {**org, **new_cfg}
    s0, s1 = plans.sections(org), plans.sections(after)
    m0, m1 = set(org.get("modules") or []), set(after.get("modules") or [])
    f0, f1 = features(org), features(after)
    lab = lambda k: SECTION_LABELS.get(k, k)  # noqa: E731
    return {"sections_on": [lab(k) for k in sorted(s1 - s0)], "sections_off": [lab(k) for k in sorted(s0 - s1)],
            "modules_on": sorted(m1 - m0), "modules_off": sorted(m0 - m1),
            "features_on": [FEATURES[k]["label"] for k in FEATURES if f1[k] and not f0[k]],
            "features_off": [FEATURES[k]["label"] for k in FEATURES if f0[k] and not f1[k]],
            "product": {"from": org.get("product_key"), "to": after.get("product_key")}}


def empty_diff(d: dict) -> bool:
    return not any(d[k] for k in ("sections_on", "sections_off", "modules_on", "modules_off", "features_on", "features_off")) and d["product"]["from"] == d["product"]["to"]
