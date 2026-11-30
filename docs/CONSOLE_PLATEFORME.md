# Console plateforme (espace éditeur)

EventStudio sert de socle à plusieurs **logiciels métier** (Wedding, Restaurant, Réception, Hôtel, DJ, Location, Son & Lumière, Agence). La console est l'espace de l'éditeur : `/platform` dans l'application.

## Trois niveaux d'espace

| Espace | Pour qui | Où |
|---|---|---|
| Console plateforme | l'éditeur (`users.platform_role = "admin"`) | `/platform` |
| Espace société | chaque société cliente et son équipe | l'application |
| Espace client final | les clients des sociétés | portail client, devis en ligne, pages publiques des modules |

## Ce que décide la console

1. **Rubriques** (`access_grid.MODULES`) : offre (`plans.py`) puis surcharges `orgs.section_overrides = {added, removed}`. Contrôle existant côté API (403) et menu.
2. **Modules métier** (`orgs.modules`).
3. **Options** (`platform_core.FEATURES`) : actives si leur rubrique ou leur module l'est, sauf retrait (`orgs.feature_overrides.removed`). Lues par le frontend via `/api/me.features` et `useMe().feature("clé")`. Options branchées dans le devis : logistique & équipe, dates de livraison / retrait, réemploi, fiche d'installation, import de devis prestataire, encadré DJ, modèles de sections, numérotation, affichage des prix.

Un **logiciel métier** (`platform.products`, initialisé depuis `platform_core.DEFAULT_PRODUCTS`) est un modèle de ces trois niveaux, avec nom commercial, couleur et vocabulaire. L'appliquer à une société écrit `product_key`, `modules`, `section_overrides`, `feature_overrides` ; le modifier ne change aucune société avant « Appliquer aux sociétés » (aperçu des différences société par société).

Une société sans logiciel ni surcharge (Exclusivity Events, Le Frenchie) garde le calcul historique : test de non-régression dans `tests_saas/test_platform.py`.

## Fonctions

- **Sociétés** : liste (logiciel, offre, utilisateurs, dernière activité, démo, verrouillage, suspension), fiche avec le sélecteur rubriques / modules / options et leur origine, aperçu des changements avant enregistrement, journal.
- **Accès support** : « Entrer » ouvre l'application dans la société avec les droits administrateur (`users.support_org_id`), bandeau visible, entrée journalisée dans le journal de la société et dans `platform.platform_audit`. La fiche de l'éditeur dans sa propre société n'est jamais modifiée. Sélecteur de société dans l'en-tête.
- **Démos** : société vide par logiciel métier, marquée démo, offre Entreprise sans facturation.
- **Suspension** : les membres d'une société suspendue reçoivent 403 ; l'accès support reste possible.
- **Verrouillage** : configuration en lecture seule dans la console (à poser sur Exclusivity Events et Le Frenchie).
- **« Voir en tant que »** : l'aperçu existant (Membres & accès) fonctionne aussi en accès support.

## Mise en service

```bash
cd backend
# 1. Se connecter une fois à l'application avec son compte, puis :
MONGO_URL="<cluster>" CONTROL_DB=platform python -m scripts_saas.grant_platform_admin <votre e-mail>
# 2. Verrouiller les sociétés historiques :
MONGO_URL="<cluster>" CONTROL_DB=platform python -m scripts_saas.grant_platform_admin --lock "Exclusivity Events" "Le Frenchie"
```

Le rôle d'éditeur n'est jamais attribuable par l'API. Aucune nouvelle variable d'environnement.

## Limites (lots suivants)

- Options masquées côté interface uniquement ; l'API accepte encore les champs correspondants.
- Vocabulaire et couleur du logiciel métier renvoyés par `/api/me.product`, pas encore appliqués aux libellés de l'interface ni à l'écran de connexion.
- Sous-domaine `admin.` et domaine du produit : après l'achat du domaine (Clerk de production, Cloudflare).
- Édition des offres, Stripe Billing, inscription publique avec choix du logiciel.
