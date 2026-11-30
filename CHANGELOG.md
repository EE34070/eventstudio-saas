# Journal des modifications

## 2026-11-30 — Console plateforme et logiciels métier

- Espace éditeur `/platform` (rôle `platform_role = admin`, attribué par script) : sociétés, sélecteur rubriques / modules métier / options avec aperçu des changements, logiciels métier modifiables et réappliqués sur demande, démos, accès support journalisé, suspension, verrouillage, journal.
- Options du devis conditionnées (`/api/me.features`, `useMe().feature`) ; rubriques surchargées par société (`orgs.section_overrides`). Sociétés historiques inchangées.
- Détail : `docs/CONSOLE_PLATEFORME.md`.

## 2026-11-29 — Module Restaurant (V1)

- Nouveau module métier `restaurant` : établissements et espaces (capacités, combinaisons, prix et minimum de dépense par créneau, options et conflits), carte et menus (allergènes INCO, FR/EN), formules prêtes à vendre, forfaits boissons, frais du restaurant (bouchon, gâteau, heure tardive, vestiaire), taxes par pays (France, Québec).
- Fiches techniques, coût matière, ratios, liste de production ; fiche de fonction versionnée ; brigade par ratios ; pré-commande par convive, menus imprimés et marque-places.
- Pages publiques : formulaire avec estimation instantanée et option en ligne, espace de préparation du client, choix des invités, questionnaire de satisfaction.
- Acompte et solde en ligne (Stripe Connect), politique d'annulation par paliers avec remboursement sur validation ; relances automatiques ; IA (analyse de demande, menu, import de carte, fiche technique, réponse).
- Détail : `docs/RESTAURANT.md`. Variables Render : `STRIPE_SECRET_KEY`, `STRIPE_CONNECT_WEBHOOK_SECRET`, `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` (et `RESTAURANT_AI_MODEL` en option).

## 2026-11-19 — Préparation du dépôt

État de l'application à cette date :

- Socle : authentification Clerk (Google, e-mail/mot de passe), multi-sociétés, six rôles, tableau de bord, événements, planning, catalogue et matériel, contacts, lieux, équipe, organisation.
- Devis et factures : TVA par ligne, acompte, PDF avec fiches produits, devis en ligne, facture d'acompte et de solde, paiements.
- Chargement du jour par véhicule et livraison du jour avec bon signé et photos.
- Envoi du devis par e-mail, relances d'impayés manuelles et automatiques.
- Lieux : plans, photos, espaces, plan d'implantation imprimable.
- Location de matériel sur une plage de dates, chevauchements d'événements.
- Signature électronique Yousign : code présent, jamais exécuté avec une clé réelle.

Dans cette version, sans changement fonctionnel :

- `.gitignore` complété (fichiers `.env`, journaux, fichiers téléversés).
- Ajout de `backend/.env.example` et `frontend/.env.example`.
- Ajout de `README.md`, `docs/ARCHITECTURE.md` et de ce journal.
- Dépendances inutilisées retirées du backend et du frontend ; un seul fichier de verrouillage (`frontend/yarn.lock`).
