# Module Restaurant

Module métier `restaurant` (à cocher dans Paramètres › Modules de la société). Spécification : prompt « Module Restaurant V2 » du 29/11/2026 (projet *Application Métier - EE*), périmètre V1.

Pour les restaurateurs, lieux et hôtels qui accueillent des événements : privatisations, groupes, anniversaires, séminaires, cocktails.

## Ce que fait le module

| Domaine | Backend | Frontend |
|---|---|---|
| Établissements, taxes du pays, acompte, annulation, frais de service | `/api/restaurant/catalog/establishments` | `Restaurant › Établissements & espaces` |
| Espaces (salle, terrasse, jardin, privatisation totale, bloc de chambres en modèle seul), capacités par configuration, combinaisons, prix et minimum de dépense par créneau | `…/catalog/spaces`, `/availability`, `/calendar`, `/bookings/block` | idem, `Calendrier` |
| Plats (14 allergènes INCO, régimes, FR/EN), menus (services au choix), formules (journée d'étude…), forfaits boissons et options, frais (bouchon, gâteau, heure tardive, vestiaire) | `…/catalog/dishes|menus|packages|extras|fees` | `Carte & formules` |
| Ingrédients, fiches techniques avec sous-recettes et rendement, coût matière, ratios, liste de production par fournisseur | `…/catalog/ingredients|recipes`, `/costs`, `/production` | `Cuisine & coûts` |
| Événement au restaurant : bloc `restaurant` de l'événement de l'application, option / confirmation de l'espace, conflits | `POST /events`, `GET|PUT /events/{id}(/block)`, `/confirm`, `/release` | `Événements`, `/restaurant/evenements/:id` |
| Chiffrage et devis : lignes calculées (espace, formule, menus, boissons, frais, complément du minimum de dépense, frais de service), taxes par catégorie fiscale | `/events/{id}/estimate`, `POST /events/{id}/quote` (constructeur de devis existant) | onglet Chiffrage & devis |
| Fiche de fonction (BEO) versionnée, PDF, marquée « modifiée » après envoi | `/events/{id}/function-sheet(/pdf)` | onglet Cuisine & allergies |
| Brigade : besoins par ratios, affectation des membres, coût dans la rentabilité | `/events/{id}/staff`, `/staff/apply-needs` | onglet Brigade |
| Pré-commande par convive, menus imprimés, marque-places | `/events/{id}/preorders`, `/menus/pdf`, `/place-cards/pdf` | onglet Pré-commandes |
| Annulation par paliers : aperçu, remboursement Stripe sur validation | `POST /events/{id}/cancel` | bouton Annuler l'événement |
| Relances automatiques (option, devis, acompte, nombre définitif, pré-commande, solde, après l'événement) | `restaurant_svc.tick` (toutes les heures, une passe par société) | Réglages, onglet Client & relances |
| IA (modèle le moins cher, propositions à valider) : analyse de demande, proposition de menu, import de carte PDF/photo, fiche technique, brouillon de réponse | `/api/restaurant/ai/*` | boutons « IA » |
| Tableau de bord | `/dashboard` | `Tableau de bord` |
| Prestataires sélectionnés : partenaires du restaurant choisis dans la base Prestataires (établissements, présentation FR/EN, conditions internes, commission), proposés sur le formulaire public, rattachés à l'événement (statut, heure d'arrivée, note) et repris sur la fiche de fonction | `…/catalog/partners`, bloc `partners` de l'événement | `Prestataires sélectionnés`, carte de l'onglet Infos de l'événement |
| Paiement en ligne : connexion du compte Stripe de la société | `/stripe`, `/stripe/connect` | Réglages |

### Pages publiques (sans compte)

| Page | API | Frontend |
|---|---|---|
| Formulaire de demande avec estimation instantanée et option en ligne (lien, iframe, QR code, Turnstile) | `/api/public/restaurant/form/{jeton}`, `/estimate`, `/submit` | `/resto/demande/:jeton` |
| Validation de l'option par e-mail | `/api/public/restaurant/option/{jeton}` | `/resto/option/:jeton` |
| Espace de préparation du client : devis, paiement, nombre définitif, allergies, apports, déroulé, titre des menus, lien invités | `/api/public/restaurant/prep/{jeton}` (+ `/pay`, `/guests-link`, `/preorders`, `/menus.pdf`, `/place-cards.pdf`) | `/resto/preparation/:jeton` |
| Choix des plats par les invités | `/api/public/restaurant/guests/{jeton}` | `/resto/invites/:jeton` |
| Questionnaire de satisfaction (lien d'avis Google si note ≥ 4, alerte interne si ≤ 3) | `/api/public/restaurant/survey/{jeton}` | `/resto/avis/:jeton` |
| Webhook Stripe Connect | `/api/webhooks/stripe-restaurant` | — |

Jetons : 256 bits aléatoires, seule l'empreinte SHA-256 est stockée (`rs_links.token_hash`, indexée dans `platform.link_index`). Un nouveau lien révoque le précédent du même type.

## Branchements sur l'existant (une seule saisie)

- Chaque événement au restaurant est un **événement** de l'application (statuts, historique, CRM, onglet Échanges) avec un champ `restaurant`.
- Le client est un **contact** (dédoublonné par e-mail ou téléphone).
- Le devis est un **devis** du constructeur existant (envoi, signature Yousign, CGV, factures d'acompte et de solde). Le paiement Stripe crée la facture d'acompte (ou de solde) et y inscrit le paiement.
- Droits : rubrique « Événements » de la grille d'accès (`access_grid` : `restaurant` → `events`). Prix d'achat et coûts masqués sans le droit « coûts » (middleware existant, clés `purchase_price`, `unit_cost`, `margin_percent`…), prix de vente masqués pour les profils qui les cachent.

## Écarts par rapport au prompt

- Pas de champ `metier` ni de console plateforme : ces lots ne sont pas encore dans `main`. Le module s'active comme les autres modules métier (`orgs.modules`).
- Formulaire de préparation et pré-commande : page publique à jeton (comme le devis en ligne) plutôt que dans le portail client Clerk, pour que le client n'ait pas à créer de compte.
- Brigade : affectation des membres de l'équipe et coût horaire par poste (Réglages) ; le recrutement d'extras reste dans Staff & missions.
- Québec : la ligne de devis porte le taux combiné (14,975 %) ; le détail TPS / TVQ est calculé par le module (chiffrage, quote.restaurant.taxes) mais le PDF du devis existant affiche un seul taux.
- Frais déclarés par le client (bouteilles, gâteau) : recalcul immédiat du chiffrage, notification à l'équipe ; le devis est régénéré par l'équipe (pas de révision automatique d'un devis signé).

## Données (base de la société)

`rs_settings`, `rs_establishments`, `rs_spaces`, `rs_bookings`, `rs_dishes`, `rs_menus`, `rs_extras`, `rs_packages`, `rs_fees`, `rs_ingredients`, `rs_recipes`, `rs_forms`, `rs_links`, `rs_preorders`, `rs_function_sheets`, `rs_reminder_logs`, `rs_surveys`, `rs_payments`, `rs_partners` ; champ `restaurant` des `events`.

## Configuration

| Variable | Rôle |
|---|---|
| `STRIPE_SECRET_KEY` | clé de la plateforme (Connect) ; en préprod, clé de test |
| `STRIPE_CONNECT_WEBHOOK_SECRET` | secret du webhook Connect (`checkout.session.completed`, `checkout.session.async_payment_succeeded`, `account.updated`) vers `/api/webhooks/stripe-restaurant` |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | anti-spam du formulaire public ; sans clé, refus en production, contrôle ignoré en développement |
| `RESTAURANT_AI_MODEL` | modèle IA (défaut `CLAUDE_MODEL`, sinon `claude-haiku-5-5`) |
| `APP_URL` | liens envoyés aux clients |

Taux de taxes par défaut (à valider avec l'expert-comptable, modifiables dans Réglages) : France TVA 10 % restauration et boissons sans alcool, 20 % alcool, location de salle, service et frais ; Québec TPS 5 % + TVQ 9,975 %, frais de service non taxés par défaut.

## Tests

`backend/tests_saas/test_restaurant.py` (17 tests) : taxes FR/QC et surcharges, minimum de dépense par créneau, frais automatiques, frais de service non taxés, formule à répartition fiscale, paliers d'annulation, coût matière (sous-recettes, rendement) et production, conflits d'espaces combinés et privatisation totale, ratios de brigade, alertes allergènes ; parcours interne complet (option, conflit, devis mis à jour, fiche de fonction versionnée, brigade, pré-commandes, PDF, annulation) ; formulaire public (estimation, option après validation de l'e-mail, une option par contact et par jour, aucune fuite des autres réservations, cloisonnement entre sociétés) ; espace de préparation, invités, questionnaire ; relances sans doublon ; expiration des options ; coûts masqués ; paiement Stripe enregistré (webhook rejoué ignoré) et remboursement à l'annulation.

## Lot V2 (structure prévue)

Billetterie d'événements, tarification selon la période, coût réel contre théorique, apporteurs d'affaires et commissions, intégrations TheFork / Zenchef / SevenRooms et caisses, écrans hôtels (blocs de chambres, rooming list).
