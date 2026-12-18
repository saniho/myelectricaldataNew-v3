---
name: catalogue
id: catalogue
path: /catalogue
description: Catalogue filtrable de toutes les offres tarifaires avec compteurs de grilles fermees
mode_client: true
mode_server: true
menu: Catalogue
---

# Catalogue

Page listant **toutes les grilles tarifaires** de l'installation (offres ouvertes comme
fermées), avec filtres, tri et compteurs. C'est l'écran de référence pour vérifier d'où
viennent les prix affichés ailleurs (comparateur, choix d'offre d'un PDL).

## Features

| Feature                         | Statut |
| ------------------------------- | ------ |
| Tableau 8 colonnes              | FAIT   |
| Recherche (nom ou fournisseur)  | FAIT   |
| Filtres fournisseur / type / puissance / état | FAIT |
| Tri par colonne                 | FAIT   |
| Compteurs (total, actives, fermées) | FAIT |
| Pagination « afficher plus »    | FAIT   |
| Panneau rafraîchissement local  | FAIT   (si `LOCAL_OFFERS_ENABLED`) |
| Export CSV                      | TODO   |

## Fichiers

| Type    | Fichier                                          |
| ------- | ------------------------------------------------ |
| Page    | `apps/web/src/pages/Catalogue.tsx`               |
| Tests   | `apps/web/src/pages/__tests__/Catalogue.test.tsx`|
| API web | `apps/web/src/api/energy.ts` (`getOfferStats`, `getLocalOffersStatus`, `refreshLocalOffers`) |
|         | `apps/web/src/api/energyQueries.ts`              |
| Backend | `apps/api/src/routers/energy_offers.py`          |
|         | `apps/api/src/services/local_offers.py`          |
| Menu    | `docs/specs/pages/_menu.md` (section Offres, n° 7) |

## Details implementation

### Colonnes (FAIT)

| Colonne     | Contenu                                                    |
| ----------- | ---------------------------------------------------------- |
| Fournisseur | nom du fournisseur (index `id → name` depuis `GET /energy/providers`) |
| Offre       | nom commercial                                              |
| Type        | libellé français (`offerTypeLabel`, jamais `BASE`/`HC_HP`) |
| Puissance   | `6 kVA`, `—` si non renseignée                              |
| Début       | `valid_from` (jj/mm/aaaa)                                   |
| Fin         | `En cours` si ouverte, sinon `valid_to` ; lignes fermées en texte atténué |
| Prix        | prix de base €/kWh (repli HP puis HC) ; détails en clair sous le prix : HC/HP, tarifs saisonniers (hiver/été), couleurs Tempo, EJP |
| Maj prix    | `price_updated_at`                                          |

Tri cliquable sur Fournisseur, Offre, Début, Fin, Prix et Maj prix (icônes `ArrowUpDown` /
`ArrowUp` / `ArrowDown`) ; le prix trie sur le prix de base (repli HP puis HC), les grilles
sans prix ferment le classement. Le tableau affiche 50 lignes puis « Afficher 100 offre(s) de
plus » : la base en compte des milliers, aucune pagination n'existe dans le codebase.

### Filtres (FAIT)

Barre standard (`docs/specs/design/components/12-filters.md`) : recherche texte
(nom ou fournisseur), fournisseur, type, puissance (valeurs présentes au catalogue en
tri croissant + « Non renseignée »), état (Toutes / Ouvertes / Fermées — règle
`isOfferExpired`, identique au filtre de `GET /energy/offers` sans `include_history`),
bouton « Réinitialiser » seulement quand un filtre est actif. État vide dédié, avec
« Réinitialiser les filtres ».

### Compteurs (FAIT)

`GET /energy/offers/stats` : total, actives (`is_active` et période non finie), et
**fermées automatiquement** (`closure_reason` non nul) avec le détail en français :
`superseded` → « remplacées », `withdrawn` → « retirées du site » (offre absente du
site du fournisseur : migration `e5f6a7b8c9d0` pour les grilles déjà retirées au
2026-12-15, puis détection automatique à chaque passage local — 3 jours d'absence
consécutive, voir `docs/server-mode/features/energy-providers-scrapers.md`,
« Retrait automatique des offres plus vendues »), `period` → « période finie »,
`auto` → « avant classement » (repli de la migration MED-165).

### Rafraîchissement local (FAIT, MED-165)

Panneau visible uniquement si `GET /energy/offers/local-status` répond `enabled: true`
(`LOCAL_OFFERS_ENABLED` en mode client) : date du dernier passage, résultat par
fournisseur, bouton « Rafraîchir les prix » → `POST /energy/offers/local-refresh`
puis invalidation des caches offres / compteurs / statut. Hors mode local, le panneau
n'est pas rendu (le serveur répond 404 sur le POST).

## Notes importantes

- La page rend son propre `<h1>` (pas de `PAGE_CONFIG` dans `PageHeader`) : le header
  automatique ne concerne que les pages configurées, comme `/logs`.
- Entrée de menu dans `offerItems` (section Offres, tous les modes), avec
  `data-tour="nav-catalogue"` ; `data-tour` sur les blocs : `catalogue-title`,
  `catalogue-stats`, `catalogue-filters`, `catalogue-table`, `catalogue-local`,
  `catalogue-refresh`, `catalogue-more`.
- Les offres sont lues avec `include_history=true` : sans elles, les grilles fermées
  (et donc le compteur) seraient invisibles.
- L'API sérialise les prix `Decimal` en chaîne (`"0.22850"`) : `toNumber` les convertit
  au rendu et au tri, sinon la colonne afficherait le texte brut et se trierait par
  ordre alphabétique.
- Les grilles sans prix de base (Tempo, saisonnières Enercoop, EJP) portent leurs
  tarifs dans des champs dédiés (`tempo_*_hc/hp`, `hc/hp_price_winter|summer`,
  `ejp_*`) : `lignesPrix` les affiche ligne à ligne, sinon la colonne resterait « — ».
