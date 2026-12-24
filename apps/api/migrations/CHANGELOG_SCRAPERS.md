# Changelog - Energy Provider Scrapers Update

## Date: 2026-12-24

### Phase 4, lot 4 : Urban Solar réécrit — 34 grilles particulières lues en direct

**Fichier**: `src/services/price_scrapers/urbansolar_scraper.py`
**Migration**: `migrations/update_urbansolar_scraper_urls.py`

Le scraper Urban Solar ne produisait **aucune offre** (0 offre en base au 24/12) : le
parsing par regex sur `extract_text` ne trouvait pas les lignes du tableau, l'identification
se faisait **par l'URL** (leçon LLUM : un PDF pro en 2e position basculait le scraper sur
`smb_hphc` inexistant, clé `bv_hphc` absente d'OFFER_INFO), et le repli embarqué était
incohérent (39,71 € / 3 kVA = l'abonnement 36 kVA confondu).

Réécriture complète, calquée sur LLUM :

- **Identification par le contenu** : « TARIFS PARTICULIERS » sans « STOCKAGE VIRTUEL » →
  SMB (2 options dans un même PDF) ; « STOCKAGE VIRTUEL » ± « CREUSES » → BV Base /
  BV HP/HC ; sinon `ValueError` → source en erreur, `site_read` faux (MED-165).
- **Lecture positionnelle** (pdfplumber `extract_words` + `lines`) : colonnes repérées par
  plages de `x`, lignes par proximité verticale (5 pt), **cellules d'énergie fusionnées**
  par les séparateurs horizontaux de la colonne. La césure de la grille BV Base
  (`y=342.7`) est donc respectée : {3, 6} kVA → 0,2001 TTC, {9 → 36} kVA → 0,1985 TTC.
- **Prix TTC** : colonne `(€/mois TTC)` pour l'abonnement, valeur la plus élevée des deux
  prix d'une cellule (TTC = HT × TVA > HT) pour l'énergie. `valid_from = 2026-08-01`
  (« Au 01/08/2026 » des 3 PDFs).
- **34 offres** : SMB Base 9, SMB HP/HC 8 (3 kVA sans abonnement), BV Base 9,
  BV HP/HC 8 (3 kVA sans abonnement) ; clé `bv_hphc` ajoutée à `OFFER_INFO`.
- **PDF professionnel retiré du périmètre** (migration) : HT seul + part fixe
  d'acheminement, incompatible avec la convention TTC ; s'il était reconfiguré, son contenu
  serait rejeté → erreur, aucune fermeture. Repli corrigé : SMB BASE 3 kVA,
  12,17 € TTC + 0,2180 TTC.
- **Tests** : 11 tests (`test_urbansolar_scraper.py`) sur les 3 fixtures PDF + le PDF pro
  (rejet) : 34 offres, césure BV Base, prix TTC, identification par le contenu,
  `fetch_offers` live (`site_read=True`), source absente, repli sans conclusion, URL pro
  reconfigurée.

## Date: 2026-12-21

### Phase 4, étape A : trois sources cassées réparées + marque Vattenfall retirée

**Migration**: `20261221_1100_f8a9b0c1d2e3_phase4_sources.py`

Constat du 21/12 : trois fournisseurs rafraîchis quotidiennement ne prouvaient plus
rien de leur site, donc la règle automatique de retrait (MED-165) ne pouvait **jamais**
les toucher (`site_read` toujours faux, 0 `offer_sightings`).

- **Enercoop** : l'annexe `29227207696786` renvoie HTTP 404 et le host nu
  `faq.enercoop.fr` n'a plus d'enregistrement DNS (seul `www.faq.enercoop.fr`, CNAME
  `enercoop.zendesk.com`, résout). Repointé vers la nouvelle annexe
  `37607556170770` (« Annexes tarifaires clients particuliers », tarifs du
  01/08/2026). Correctif de lecture : le nouveau PDF renomme l'offre saisonnière
  « Flexibilité - 2 saisons » (au lieu de « Flexi Watt - 2 saisons ») → les **4
  sections** se lisent (33 grilles : BASE 9, HC_HP 8, Nuit & Week-end 8, SEASONAL 8).
- **Octopus** : la page HelloWatt `/fournisseurs/octopus-energy/eco-conso` renvoie
  HTTP 404 (lecture partielle → aucun retrait possible). Repointée vers
  `/octo-eco-fixe`, et le scraper produit désormais le nom officiel **« OctoEco
  Fixe »** (issue #1 : `Eco-conso Fixe` → OctoEco) ; « Octopus Eco-saison » est
  conservé tel quel. 18 grilles OctoEco + 17 Eco-saison relues en direct.
- **Vattenfall — marque retirée** : la cession à Alterna énergie (signée le
  13/02/2026, autorisée le 09/03/2026 — décision 26-DCC-66) est effective depuis le
  **01/07/2026** ; `vattenfall.fr` redirige intégralement (301) vers
  `alterna-energie.fr` et plus aucune grille n'est publiée. La migration ferme ses
  **18 grilles** (« Électricité Verte Équilibre », `withdrawn`, horodatage fixe
  `2026-12-21 11:00:00`, `is_active` intact) et vide `scraper_urls` ; le fichier
  `vattenfall_scraper.py` est supprimé et le fournisseur retiré de
  `PriceUpdateService.SCRAPERS` (10 scrapers au lieu de 11).

Chaque réécriture d'URL n'a lieu que si l'ancienne valeur est encore en base (une
personnalisation administrateur n'est pas écrasée) ; `downgrade` = URLs d'origine +
rouverture des seules grilles de cette migration.

- **Tests** : cycle upgrade → idempotence → downgrade → re-upgrade sur copie de la
  base de production, parsing des 4 sections Enercoop et des 2 pages HelloWatt
  Octopus vérifiés sur les sources réelles, `ruff check`/`ruff format` verts sur la
  migration, suite `tests/services/test_price_scrapers/` : 45 OK, 1 échec pré-existant
  (EDF, hors périmètre).

## Date: 2026-12-21

### Complément de l'audit MED-165 : fermeture des grilles oubliées (tous types)

**Migration**: `20261221_1000_e7f8a9b0c1d2_close_audit_leftovers.py`

La migration d'audit `b3c4d5e6f7a8` (16/12) ne ciblait que `offer_type='BASE'` :
les grilles `HC_HP`, `SEASONAL` et `HC_NUIT_WEEKEND` des offres retirées étaient
restées ouvertes (186 grilles TotalEnergies/ALPIQ lot 1, 292 grilles lot 3), et les
noms d'Ekwateur de la migration ne matchaient pas la base (`Electricité 100% verte
fixe/variable`, `Électricité verte Europe/France` — jamais fermées).

- **Cible** : le **produit** (fournisseur + nom exact), tous types tarifaires et
  variantes promotionnelles confondus, sans filtre `offer_type`.
- **594 grilles fermées** : lot 1 en `withdrawn` (TotalEnergies `Access` /
  `Fixe 2 ans` / `Standard Fixe` / `Online`, ALPIQ `Électricité Eco` / `Horizon`) +
  famille **ALPIQ `Électricité Stable`** (verdict du 21/12 : la seule grille publiée
  sur `particuliers.alpiq.fr` est `Électricité Sérénité`, valable du 01/11/2026) ;
  lot 3 en `superseded` (Enercoop `BasicWatt`/`FlexiWatt*`, Ekwateur anciens noms,
  Octopus `Eco-conso Fixe`/`Eco Fixe Base`, ALPIQ `Électricité Référence`).
- **Idempotent** (`valid_to IS NULL`) ; `downgrade` horodaté à une valeur fixe → ne
  rouvre que les lignes de CETTE migration (l'audit du 16/12 et MED-159 sont
  conservés). `is_active` intact (règle MED-165).
- **Hors périmètre** : Priméo (40 grilles), lot 2 `Essentielle`/`Verte Fixe`
  (règle automatique, fermeture attendue le 22/12), Ekwateur `Voiture Électrique` /
  `Électricité verte - Prix fixe`, TotalEnergies `Spéciale Electricité` /
  `Verte Fixe Electricité`, Octopus `Eco Fixe HPHC` (non listé dans l'issue #1).
- **Tests** : cycle upgrade → idempotence → downgrade → re-upgrade sur copie de la
  base de production (594 lignes exactement = cibles, motifs conformes, 0 collatérale),
  conformité ligne à ligne + `ruff check/format` verts.

## Date: 2026-12-18

### Phase 3 : repointage des scrapers TotalEnergies, ALPIQ et Ekwateur

**Migration**: `20261218_1000_c4d5e6f7a8b9_update_scraper_urls_phase3.py`

Objectif de l'issue #1 : les scrapers pointent vers les offres **réellement vendues**,
et les mises à jour d'offres restent **100 % automatiques** (aucune action manuelle).

- **TotalEnergies** (`totalenergies_scraper.py`) : les 4 grilles PDF en vigueur
  remplacent les anciennes — `Fixe 3 ans Electricité`, `Heures Eco Electricité`,
  `Heures Eco+`, `Charge'Heures` (50 grilles au total, repli embarqué si le PDF est
  injoignable). `valid_from` extrait du texte des PDF (« 23 nov. 2026 »,
  « 1 déc. 2026 »). Clôt l'audit lot 2 : `Essentielle` / `Verte Fixe` / `Online`
  ne sont plus produits, les sightings ferment donc les lignes automatiquement.
- **ALPIQ** (`alpiq_scraper.py`) : uniquement `gtr_elec_part.pdf` →
  `Électricité Sérénité` (17 grilles, paliers 3-6 et 7-36 kVA comblés, tableau retenu :
  ≥ 8 lignes × 18 colonnes). `valid_from` du bloc « Valable à compter du 01/11/2026 ».
  L'ancienne grille `PRIX_STABLE_18.pdf` (Référence/Stable) est abandonnée.
- **Ekwateur** (`ekwateur_scraper.py`) : les prix ne sont **nulle part lisibles** sur
  le site (page prix sans tableau, API quotations en 500, fiches descriptives sans
  grille) → **grille documentée du 01/10/2026 en `TARIFF_GRID`** (source de vérité
  datée, façon Priméo), 36 grilles `Offre 100% européenne` / `Offre 100% française`.
  Les **noms** sont lus en direct sur `https://ekwateur.fr/electricite-verte/`
  (`site_read=True` si trouvés, `used_fallback=True` pour les prix) ; page lue sans
  noms → `return []` (pas de ressuscitation d'anciens noms) ; site inaccessible →
  grille documentée avec `site_read=False`.
- **Migration** : met à jour `scraper_urls` des 3 fournisseurs (conditions `LIKE` sur
  les anciens motifs → idempotente, littéraux JSON inline). Les 40 grilles Priméo sont
  intactes.
- **Tests** : `test_totalenergies_scraper.py` (14), `test_alpiq_scraper.py` (12),
  `test_ekwateur_scraper.py` (11) — parsing sur tableaux synthétiques + fake
  `pdfplumber`/`httpx`, aucun PDF embarqué, aucun réseau.

## Date: 2026-12-16

### Détection automatique des offres retirées du site (MED-165)

**Migration**: `20261216_1200_f7a8b9c0d1e2_offer_sightings.py`

- **Règle** : une offre est fermée si elle n'est plus disponible sur le site du
  fournisseur, ou si sa date de fin de souscription est dépassée. Le premier critère
  devient **automatique** : plus besoin d'une migration à la main pour chaque retrait.
- **Table `offer_sightings`** : une ligne de produit `(provider_id, offer_line,
  offer_type)` vue lors d'un scraping réussi est trackée (`last_seen_at`, `miss_count`,
  `first_missed_at`, `last_missed_at`).
- **Drapeau `site_read`** (base + 11 scrapers) : `True` seulement si toutes les sources
  du fournisseur ont été lues sans erreur. Sans lui, une absence ne prouve rien et le
  compteur ne bouge pas (repli Enercoop/Ekwateur/Vattenfall, lecture partielle EDF…).
  Priméo : `site_read = offer_url is not None` (grille en ligne, prix relevés manuels).
- **Seuil 3 absences consécutives, granularité journalière** : un rafraîchissement
  manuel répété le même jour ne cumule qu'une absence — fermeture au plus tôt après 3
  jours. Fermeture : `closure_reason='withdrawn'` (« retirées du site »), toutes les
  grilles de la ligne.
- **Réouverture** : ligne de nouveau vendue → `valid_to`/`closure_reason` vidés,
  `is_active` à vrai, compteur remis à zéro.
- **Garanties** : jamais les contributions utilisateur ni les lignes que le scraper n'a
  jamais produites (pas de sighting = hors périmètre) ; `offers_closed` remonte dans la
  réponse de `POST /energy/offers/local-refresh` et le total du panneau Catalogue.
- **Tests** : 5 scénarios dans `tests/unit/test_offres_locales.py` (fermeture à 3 jours,
  ligne jamais vue préservée, lecture partielle sans effet, réouverture, une absence
  par jour).

### Audit des 11 fournisseurs : offres plus vendues sur leur site

**Migration**: `20261216_1300_b3c4d5e6f7a8_withdraw_audit_offers.py`

- **Méthode** : chaque scraper exécuté puis son output comparé aux lignes ouvertes en
  base (70 entrées présumées absentes sur 8 fournisseurs), puis **vérification manuelle
  de chaque ligne sur le site officiel** du fournisseur (renommages, options
  d'un produit courant et offres toujours vendues exclus).
- **Confirmés retirés (lot 1 — `closure_reason='withdrawn'`)** :
  - **EDF « Tempo »** (8 grilles 6-36 kVA, TEMPO) : l'offre autonome n'existe plus,
    l'option Tempo est rattachée à Tarif Bleu (le scraper produit bien
    `Tarif Bleu [TEMPO]`, jamais `Tempo` — aucun risque de régénération) ;
  - **Octopus « UFC 2025 »** (9 grilles 3-36 kVA, BASE) : opération groupe UFC Que
    Choisir clôturée le 20/12/2025 (page officielle « L'opération … est officiellement
    terminée »), aucune édition 2026 ;
  - **TotalEnergies** : `Access`, `Fixe 2 ans Electricité`, `Standard Fixe Electricité`,
    `Online (ancienne offre)` — bannière officielle « L'offre X n'est plus disponible » ;
  - **ALPIQ** : `Électricité Eco`, `Électricité Horizon` — aucune trace sur le site,
    fiches en 404, absentes du tunnel de souscription.
- **Zombies de renommage (lot 3 — `closure_reason='superseded'`)** : l'ancien nom n'est
  plus vendu, le produit vit sous un nouveau nom déjà produit par le scraper :
  Enercoop `BasicWatt` / `FlexiWatt` et ses variantes, Ekwateur `Électricité 100% verte
  fixe/variable` / `Électricité verte Europe/France`, Octopus `Eco-conso Fixe` /
  `Eco Fixe Base`, ALPIQ `Électricité Référence`.
- **Lot 2 — non fermé volontairement** : TotalEnergies `Essentielle` / `Verte Fixe`
  (fiches « n'est plus disponible » mais grilles PDF encore publiées, seules sources du
  scraper → fermer serait défait la nuit suivante) et ALPIQ (grilles `gtr_elec_part.pdf`
  / `PRIX_STABLE_18.pdf` à vérifier). Traitement en Phase 3 (repointer les sources).
- **Encore vendues — jamais fermées** : EDF Vert électrique / Zen Fixe / Zen Online /
  Zen Week-End Plus, Engie, Alterna, Enercoop nouveaux noms, TotalEnergies
  Charge'Heures / Fixe 3 ans / Heures Eco / Spéciale Électricité et Gaz, ALPIQ Sérénité /
  Stable, Ekwateur nouveaux noms, Octopus OctoEco Fixe / Intelligent / Drive Pack / Go,
  Vattenfall, Mint, Priméo.
- **Pourquoi une migration** : ces lignes n'ont jamais eu de sighting (absentes dès
  l'arrivée de la règle automatique) — elles ne peuvent donc pas être fermées seules.
- Vérifié sur copie de la base de production : upgrade → downgrade -2 → re-upgrade,
  idempotent, `offer_sightings` créée, 18 grilles fermées (lot 1 + lot 3), lot 2 et
  40 grilles Priméo intactes.

## Date: 2026-12-15

### Priméo Énergie : fin de l'offre fantôme « Fixe -20% »

**Migration**: `20261215_1000_d4e5f6a7b8c9_close_primeo_phantom.py`

- **Bug** : l'URL de la grille « Fixe -20% » était retirée du site (HTTP 404) et le parseur embarquait des prix codés en dur (relevé du 2025-12-12) : chaque rafraîchissement « réussissait » avec ces valeurs et régénérait 17 lignes sous un nom que le site ne vend plus.
- **Site** : Priméo ne vend plus qu'une offre, **Offre Fixe Sereine** (prix bloqué jusqu'au 31/07/2029, applicable depuis le 04/11/2026), grille `GT-FD_Offre-Fixe-Sereine.pdf` — dont le tableau de prix est publié **en image** (aucun prix extractible en texte).
- **Correctif scraper** (`primeo_scraper.py`) :
  - URL de la grille en vigueur ; les URLs de la base passent en premier, celle du code sert de repli (une URL morte en base ne condamne plus le scraper)
  - suppression du parseur de prix et de toutes les valeurs codées en dur : `FALLBACK_PRICES` EST le relevé manuel daté (2026-12-15), intégralement vérifié par `tests/services/test_price_scrapers/test_primeo_scraper.py`
  - `valid_from` daté au 04/11/2026 (2026-11-03 23:00 UTC) au lieu du premier du mois courant
  - SSL vérifié (le certificat du site est de nouveau valide), contrôle `%PDF` sur la réponse
- **Migration** : fermeture des 17 lignes « Fixe -20% » (`valid_to` + `closure_reason = 'superseded'`, `is_active` intact MED-165) et remplacement de l'URL de scraping en base par la grille en vigueur (uniquement si elle pointe encore vers l'URL retirée).
- **Admin** : labels d'URL mis à jour (`Offre Fixe Sereine (PDF)`), bandeau « données de secours » reformulé pour couvrir le cas « grille en ligne mais tableau illisible ».

### Priméo Énergie : fermeture des offres retirées du site

**Migration**: `20261215_1200_e5f6a7b8c9d0_withdraw_primeo_offers.py`

- **Règle de fermeture** : l'offre est fermée si elle n'est plus disponible sur le site du fournisseur, ou si la date de fin de souscription annoncée dans ses conditions est dépassée.
- **Constat** : le site Priméo ne commercialise plus qu'**Offre Fixe Sereine** (accueil, pages, CGV, tunnel de souscription) et aucune des trois lignes restantes ne porte de date de fin de souscription dans ses documents (grilles, fiches descriptives « sans engagement », CGV) — seul le critère de non-disponibilité s'applique.
- **Fermeture des 40 grilles** (`valid_to` + `closure_reason = 'withdrawn'`, `is_active` intact MED-165) :
  - « Fixe Eco -15% » (17) : ses deux grilles PDF sont en HTTP 404, aucune URL de remplacement sur le site ;
  - « Essentielle Verte » (18) et « Fidélité Verte » (5) : grilles encore téléchargeables (200) mais sans référencement commercial.
- **Aucune régression possible** : aucun scraper ne produit plus ces lignes (derniers relevés : Essentielle au 08/10/2026, Fidélité et Fixe ECO au 05/02/2026) — contrairement à l'offre fantôme « Fixe -20% », rien ne peut les régénérer.
- **Affichage** : nouveau motif `withdrawn` → « retirées du site » dans les compteurs du catalogue (`MOTIFS_FERMETURE`, spec `docs/specs/pages/06-catalogue.md`).

## Date: 2025-01-22

### Summary

Complete overhaul of the energy provider pricing system with dynamic URL management, provider logos, and improved scraper architecture.

## Database Changes

### 1. Added `scraper_urls` field to `energy_providers` table

**Migration**: `add_scraper_urls_to_providers.py`

```sql
ALTER TABLE energy_providers
ADD COLUMN scraper_urls JSON;
```

**Purpose**: Store scraper URLs in database for dynamic configuration without code redeployment.

**Initial values**:
- **EDF**: 2 URLs (Tarif Bleu, Zen Week-End)
- **Enercoop**: 1 URL (PDF tariff sheet)
- **TotalEnergies**: 2 URLs (Eco Electricité, Verte Fixe)
- **Priméo Énergie**: 1 URL (Offre Fixe -20%)

### 2. Updated `logo_url` for all providers

**Method**: Direct SQL update

```sql
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/edf.fr' WHERE name = 'EDF';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/enercoop.fr' WHERE name = 'Enercoop';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/totalenergies.com' WHERE name = 'TotalEnergies';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/primeo-energie.fr' WHERE name = 'Priméo Énergie';
```

**Purpose**: Use reliable Clearbit Logo API instead of provider-specific URLs (which had CORS issues).

## Backend Changes

### Models (`src/models/energy_provider.py`)

**Added field**:
```python
scraper_urls: Mapped[list | None] = mapped_column(JSON, nullable=True)
```

### API Endpoints (`src/routers/energy_offers.py`)

**Changed**:
1. **Line 34**: Added `"scraper_urls": p.scraper_urls` to provider response
2. **Line 104**: Added `"is_active": o.is_active` to offer response (critical fix for "0 offre active" bug)
3. **Lines 512-513, 526**: Added support for updating `scraper_urls` via PUT endpoint

### Scrapers

#### EDF (`src/services/price_scrapers/edf_scraper.py`)
- Added `scraper_urls` parameter support
- Uses database URLs if provided, falls back to hardcoded URLs
- 49 offers total

#### Enercoop (`src/services/price_scrapers/enercoop_scraper.py`)
- **Major rewrite**: Changed from HTML scraping to PDF parsing
- **URL updated**: Now uses official PDF tariff sheet
- **All offer types implemented**:
  - BASIC WATT (BASE) - 9 offers
  - FLEXI WATT HC (HC_HP) - 8 offers
  - FLEXI WATT NUIT ET WEEKEND (WEEKEND) - 8 offers
  - FLEXI WATT 2 SAISON (SEASONAL) - 8 offers
- Total: 33 offers (was 17)
- Fallback mechanism added

#### TotalEnergies (`src/services/price_scrapers/totalenergies_scraper.py`)
- Changed from HTML to PDF parsing
- Support for 2 PDFs (Eco Electricité, Verte Fixe)
- Fixed bug: `self.PRICING_URL` → correct URL usage
- 34 offers total (Verte Fixe BASE/HC_HP + Online BASE/HC_HP)

#### Priméo Énergie (`src/services/price_scrapers/primeo_scraper.py`)
- **New scraper** created
- Offers: "Fixe -20%" (17 offers)
- SSL verification disabled (`verify=False`) due to certificate issues
- Fallback data included

### Service (`src/services/price_update_service.py`)

**Changed**:
- **Line 10**: Added `PrimeoEnergiePriceScraper` import
- **Line 24**: Added "Priméo Énergie" to SCRAPERS dict
- **Line 69**: Modified to pass `scraper_urls` from database to scraper constructor

## Frontend Changes

### Types (`apps/web/src/api/energy.ts`)

**Added fields**:
```typescript
export interface EnergyProvider {
  scraper_urls?: string[]  // Line 8
  // ...
}

export interface EnergyOffer {
  is_active?: boolean  // Line 104
  // ...
}
```

### Admin Page (`apps/web/src/pages/AdminOffers.tsx`)

**Major changes**:

1. **State management** (Lines 67-70):
   - Added `editingScraperUrls`, `scraperUrlsInput`, `savingScraperUrls`

2. **Data fetching** (Line 96):
   - Changed from `getAdminOffers(true)` to `energyApi.getOffers()`

3. **Count calculation** (Lines 496-503, 627-628):
   - Created separate `allOffersByProvider` for accurate counts
   - Fixed "0 offre active" bug by using unfiltered data for counts

4. **Provider support** (Line 631):
   - Added 'Priméo Énergie' to `hasProvider` list

5. **Logo display** (Lines 654-671):
   - Wrapped in 16×16 container
   - Added error handling
   - Falls back to Zap icon on load failure

6. **URL display** (Lines 714-759):
   - Added URL labels mapping
   - Display each URL with descriptive label
   - Edit button for URL management

7. **Edit modal** (Lines 2186-2267):
   - Complete modal UI for editing scraper URLs
   - Save functionality with API call
   - Validation and error handling

## Bug Fixes

### Critical: "0 offre active" Display Bug

**Root cause**: API endpoint `/energy/offers` was not returning the `is_active` field.

**Fix**: Added `"is_active": o.is_active` at line 104 in `energy_offers.py`.

**Impact**: Active offer counts now display correctly (e.g., "EDF: 49 offres actives").

### Enercoop Scraper Failures

**Root cause**: URL redirect + HTML parsing returning empty + no fallback.

**Fix**:
1. Updated to PDF URL
2. Added comprehensive fallback with all 33 offers
3. Changed error logging to warnings

### Logo Display Issues

**Root cause**: Original logo URLs had CORS issues and were not publicly accessible.

**Fix**: Migrated to Clearbit Logo API which provides:
- Public access without CORS restrictions
- Reliable availability
- Automatic logo fetching by domain

### Priméo Énergie SSL Certificate Error

**Root cause**: `[SSL: CERTIFICATE_VERIFY_FAILED]`

**Fix**: Added `verify=False` to httpx.AsyncClient in Priméo scraper.

## Documentation Updates

1. **`docs/pages/admin-offers.md`**:
   - Updated to mention 4 providers (was 3)
   - Added logo and URL management features
   - Added URL labels for each provider

2. **`docs/features-spec/energy-providers-scrapers.md`** (NEW):
   - Complete technical documentation
   - Scraper architecture explanation
   - How to add new scrapers
   - API endpoints reference
   - Fallback mechanism details

3. **`apps/api/src/services/price_scrapers/README.md`** (NEW):
   - Developer guide for scrapers
   - Usage examples
   - Testing procedures
   - Common issues and solutions

4. **`CLAUDE.md`**:
   - Added Energy Provider Scrapers section
   - Updated backend structure documentation
   - Added database model relationships

## Migration Steps (Applied)

```bash
# 1. Add scraper_urls column
docker compose exec backend python /app/migrations/add_scraper_urls_to_providers.py

# 2. Update logos
docker compose exec postgres psql -U myelectricaldata -d myelectricaldata << 'EOF'
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/edf.fr' WHERE name = 'EDF';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/enercoop.fr' WHERE name = 'Enercoop';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/totalenergies.com' WHERE name = 'TotalEnergies';
UPDATE energy_providers SET logo_url = 'https://logo.clearbit.com/primeo-energie.fr' WHERE name = 'Priméo Énergie';
EOF
```

## Testing Checklist

- [x] API returns `scraper_urls` in provider response
- [x] API returns `is_active` in offer response
- [x] Active offer counts display correctly
- [x] Logos display on admin page
- [x] All 4 scrapers work with fallback
- [x] URL edit modal functional
- [x] Preview endpoint returns proper diff
- [x] Refresh endpoint updates offers
- [x] Frontend handles missing `scraper_urls` gracefully

## Statistics

**Before**:
- 3 providers (EDF, Enercoop, TotalEnergies)
- ~100 total offers
- Hardcoded scraper URLs
- No provider logos
- Enercoop: only 17 offers

**After**:
- 4 providers (+ Priméo Énergie)
- ~133 total offers
- Dynamic scraper URLs (editable via admin)
- Provider logos via Clearbit API
- Enercoop: 33 offers (all types)
- Improved error handling and fallbacks

## Date: 2026-12-22

### Phase 4, étape B : OHM réécrit + détection de retrait robuste (issue #1)

**Scrapers concernés** : OHM (réécriture complète), LLUM energie, Happ-e, Gaz de Bordeaux,
Plenitude, Urban Solar — 6 fournisseurs ajoutés au registre `PriceUpdateService.SCRAPERS`.

- **OHM** : `ohm_scraper.py` réécrit. Découverte des grilles par sondage HEAD mensuel
  (fenêtre 24 mois, du plus récent au plus ancien) sur `/grilles/elec/YYYY/MM/ELEC-*.pdf`,
  complété par le scan des pages d'offre pour les slugs inconnus. Parsing positionnel
  sans OCR : détection page-table par en-tête `HTT`/`TTC`, puissances 3..36 alignées à
  gauche, colonne TTC retenue, répartition des cellules fusionnées par programmation
  dynamique. 12 lignes de produit (Classique, Extra Eco, Premi'Ohm, Sérénité Fixe 1 an,
  Sérénité Fixe 2 ans, Week-end, Ohm Saisons, Prix Réservé) × puissances 3..36 kVA → 470
  grilles. Prix TTC corrigés (le parsing MED-62 était faux).
- **Mécanisme `unreadable_lines`** : une grille publiée mais non extractible (page
  rasterisée, ex. `ELEC-OhmSaisons_2027`) déclare sa ligne attendue dans
  `BasePriceScraper.unreadable_lines`. La détection de retrait (`_process_withdrawal_detection`)
  ne conclut ni en présence ni en absence pour ces lignes — pas de fermeture à tort.
- **Garde-fou anti fermeture de masse** : si le sondage retrouve 0 ou moins de la moitié
  des slugs du catalogue, `site_read` reste faux et aucune ligne n'est fermée.
- **5 autres scrapers** : `site_read = not errors` (une source introuvable/illisible
  empêche de conclure sur l'absence d'une ligne ; le repli sur les données connues ne
  prouve rien sur le site). `validate_data` concrète dans `BasePriceScraper` (nom,
  abonnement, puissance, prix plausibles < 1 €/kWh).
- **`price_update_service.py`** : recherche de fournisseur insensible à la casse
  (« Gaz de bordeaux » ≡ « Gaz de Bordeaux ») ; `unreadable_lines` transmis à
  `_process_withdrawal_detection`.
- **Tests** : `tests/services/test_price_scrapers/test_ohm_scraper.py` (9 tests sur les
  9 grilles réelles), `tests/unit/test_offres_locales.py` (+1 test ligne illisible ne
  compte pas son absence). Suite : 79 OK, 1 échec pré-existant (EDF fallback, hors
  périmètre).

## Date: 2026-12-23

### Correctifs post-déploiement étape B : fermetures à tort + grilles Gaz de Bordeaux manquantes

**Scrapers concernés** : tous (règle de fermeture `superseded`), Gaz de Bordeaux.

- **`_deactivate_superseded_local` conditionné à `site_read` (MED-165)** : la fonction
  fermait les grilles absentes du scraping **même lors d'un repli ou d'une lecture
  partielle**. Constat en production : Plenitude (repli → 1 puissance) avait fermé 8
  grilles « Pleniweb 1 an » et Gaz de Bordeaux (lecture échouée le 22/12) 26 grilles
  NovaFixe/NovaFlex. Un repli ne prouve rien : la fermeture n'a lieu que si le site a
  été lu intégralement ce passage, comme pour la détection de retrait. Les lignes
  `unreadable_lines` sont désormais aussi exclues de cette fermeture (cohérence avec
  `_process_withdrawal_detection` : ni présence ni absence).
- **Gaz de Bordeaux — puissances ≥ 18 kVA** : le `continue` sur `abonnementBase` absent
  sautait aussi le bloc HC/HP. L'API de souscription publie bien 18/24/30/36 kVA avec
  `abonnementHPHC` + prix HP/HC (option BASE non proposée à ces puissances). Le scraper
  produit désormais **26 grilles** au lieu de 18 (5 BASE + 8 HC/HP par offre).
- **Remise en service** : les 8 grilles Plenitude fermées à tort sont rouvertes par
  script de données (`valid_to`/`closure_reason` vidés) ; les 26 grilles Gaz de Bordeaux
  fermées sont recréées automatiquement au prochain rafraîchissement.
- **`_save_offer` : plus de doublons à la remise en service** : le tri
  `is_active.desc()` ne discrimine pas une grille fermée (elle garde `is_active=True`,
  MED-159) : la version fermée recevait les valeurs du site et se réactivait à côté de
  l'active — **302 doublons OHM** constatés le 23/12 au premier refresh. Le tri porte
  désormais sur `valid_to IS NULL` (grille ouverte d'abord), puis `updated_at`. Les 302
  doublons ont été fermés (`superseded`) : 470 grilles OHM actives, aucun doublon.
- **Tests** : `tests/services/test_price_scrapers/test_gdb_scraper.py` (4 tests sur les
  réponses API réelles en fixture : puissances ≥ 18 kVA, lecture intégrale, source en
  erreur, tout en erreur), `tests/unit/test_offres_locales.py` (+2 tests : un repli ne
  ferme pas les autres puissances de la ligne ; une clé déjà ouverte ne réactive pas la
  version fermée). Suite : 120 OK, 1 échec pré-existant (EDF fallback, hors périmètre).

## Date: 2026-12-23

### Phase 4, lot 1 : Happ-e relu en direct (fourniture + acheminement)

**Scrapers concernés** : Happ-e (`happe_scraper.py`).

- **Réseau** : `happ-e.fr` renvoie HTTP 403 aux clients sans profil de navigateur — les
  deux URLs du fournisseur n'étaient donc jamais lues. Le scraper envoie un
  `User-Agent` de navigateur (`BROWSER_HEADERS`) : les deux PDFs répondent 200.
- **Lecture réelle** : `happe_scraper.py` réécrit (pdfplumber, sans OCR). Page de l'offre
  repérée par `Comptage Simple` + `Comptage Heures Pleines` + `Prix en €/kWh`, sections
  BASE / HC_HP, rangées d'abonnement `puissance HTT TTC` (colonnes remises dans l'ordre :
  la fiche coupe la rangée 36 kVA sur deux lignes), prix d'énergie à 5 décimales
  dédoublonnés, section TURPE retenue par titre exact « … - COURTE UTILISATION » (la
  grille MOYENNE est exclue), date de vigueur lue → `valid_from`.
- **Convention « tout compris »** : la base publie l'abonnement en €/mois TTC et le kWh
  en €/kWh TTC, fourniture + acheminement compris (comme Urban Solar, LLUM et les
  abonnements TRV d'Alpiq/Ekwateur). Les PDFs séparent les deux parts → le scraper les
  additionne : abonnement = (fourniture TTC annuelle + part fixe TURPE CU4 TTC) / 12,
  kWh = fourniture + part variable CU4 pondérée (151/365, saison haute novembre→mars).
  Tous les compteurs Linky sont facturés en CU4, y compris en option Base (délibération
  CRE 2024-42 : les FTA non saisonnalisées ont disparu au 01/08/2024).
- **Résultat** : 17 grilles (9 BASE 3→36 kVA, 8 HC_HP 6→36 kVA), dédupliquées entre les
  deux documents. Abonnements 11,87 → 51,41 €/mois, **identiques** à ceux de Selectra ;
  Base 0,28252 €/kWh (Selectra 0,2845, écart 0,7 %). `valid_from = 2026-12-01`.
- **MED-165** : `errors` exposé sur le scraper, `site_read = not errors` ; source
  absente ou PDF illisible → lecture partielle sans conclusion. Le repli sur la grille
  connue (11,87 / 0,28252, 3 kVA) n'a lieu que si les **deux** PDFs tombent :
  `used_fallback=True`, `site_read` faux, aucune ligne fermée.
- **Tests** : `tests/services/test_price_scrapers/test_happe_scraper.py` (10 tests :
  lecture complète des 2 PDFs, déduplication, formules d'abonnement et d'énergie, profil
  de navigateur, source absente, PDF invalide, repli sans conclusion), fixtures PDF sous
  `tests/fixtures/happe/`. Validation live : `site_read=True`, `errors=[]`, 17 offres.
  Suite `tests/services` : 68 OK, 1 échec pré-existant (EDF fallback, hors périmètre) ;
  `ruff check` vert sur les fichiers touchés.

## Date: 2026-12-23

### Phase 4, lot 2 : Plenitude relu en direct (grille à 10 valeurs)

**Scrapers concernés** : Plenitude (`plenitude_scraper.py`).

- **Cause de l'échec** : la regex `(\d+)\s+kVA\s+([\d\s,]+)…` agrège les nombres de la
  ligne en un seul token → `float('134.64174.360…')` lève `ValueError` **à chaque
  passage** (log « Erreur parsing PDF Plenitude » constaté en prod le 23/12). Le
  scraper retombait donc sur son repli : 1 grille mise à jour, 17 grilles figées.
- **Lecture réelle** : une ligne de tableau porte **10 nombres** —
  `abo_HT abo_TTC base_HT base_TTC aboHC_HT aboHC_TTC HP_HT HP_TTC HC_HT HC_TTC` —
  (4 quand la puissance n'a pas de colonnes HP/HC). Chaque nombre est relevé
  individuellement (format français, millaires acceptés), chaque paire HT/TTC est
  contrôlée (bande de taxes : abonnement ×1,2-×1,5, énergie ×1,35-×1,7), et les 9
  puissances doivent être présentes.
- **Offre identifiée par le titre du document** (« Offre de fourniture d'électricité
  Pleniweb/Plenifix »), jamais par l'URL : un lien personnalisé en base ne peut pas
  changer l'offre publiée. Date de grille (`souscription du 01/10/2026`) → `valid_from`.
- **Convention** : la note (5) du PDF indique que l'abonnement inclut la CTA (part
  d'acheminement) et que le kWh inclut la CSPE — grille « tout compris », aucune
  addition, seulement `abonnement_annuel_TTC / 12` → €/mois TTC. Valeurs identiques à
  Selectra/LesFurets (3 kVA : 14,53 €/mois, 0,18373 €/kWh).
- **Résultat** : 35 grilles — Pleniweb 1 an 9 BASE + 9 HC_HP, Plenifix 1 an 9 BASE +
  8 HC_HP (le 3 kVA Plenifix n'a pas de colonnes HP/HC : absence publiée, pas
  supposée). Corrige la seule grille fausse en base (Pleniweb BASE 3 kVA : 134,64 €/an
  et 0,20659 issus du repli → 14,53 €/mois et 0,18373).
- **MED-165** : `errors` exposé, `site_read = not errors` ; repli (14,53 / 0,18373)
  uniquement si les **deux** PDFs tombent : `used_fallback=True`, `site_read` faux,
  aucune ligne fermée.
- **Tests** : `tests/services/test_price_scrapers/test_plenitude_scraper.py` (8 tests :
  lecture des 2 grilles, conversion annuel → mensuel, identification par le titre,
  document étranger rejeté, source absente, repli), fixtures PDF sous
  `tests/fixtures/plenitude/`. Validation live : `site_read=True`, `errors=[]`, 35
  offres. `ruff check` vert sur les fichiers touchés.

## Date: 2026-12-23

### Phase 4, lot 3 : LLUM relu en direct (grille saisonnière SEASONAL)

**Scrapers concernés** : LLUM energie (`llum_scraper.py`).

- **Cause de l'échec** : l'ancienne seconde URL (fiche TRV août 2024) ne publie pas de
  grille et le scraper ne lisait que la page 0 du PDF combine sans extraire les prix
  kWh. Résultat : 1 offre BASE avec `base_price=0,13565` (valeur du repli), les 16
  autres grilles sans mise à jour.
- **Lecture réelle** : `llum_scraper.py` réécrit (pdfplumber, pas d'OCR). La page unique
  porte deux sections repérées par leur titre (jamais par l'URL) : « Offre BASE (CU4) »
  (9 puissances) et « Offre HEURES PLEINES / HEURES CREUSES (MU4) » (8 puissances). Les
  abonnements sont déjà en €/mois TTC (pas de conversion). Les prix kWh saisonniers (8
  valeurs à 5 décimales sur la ligne 15 kVA, cellules fusionnées) sont séparés en
  `hp_price_winter`/`hc_price_winter` (saison haute, hiver) et `hp_price_summer`/
  `hc_price_summer` (saison basse, été). Le 3 kVA n'a pas de colonnes HP/HC (absence
  publiée, pas supposée).
- **Convention** : la grille est « tout compris » (fourniture + acheminement inclus, bloc
  Taxes du PDF). Abonnement et kWh publiés en TTC, aucune addition.
- **Résultat** : 17 offres SEASONAL (9 BASE CU4 + 8 MU4), abonnements 12,13 → 56,28
  €/mois, `valid_from = 2026-12-01`.
- **Migration** : `update_llum_scraper_url.py` remplace `scraper_urls` de LLUM par l'URL
  combine unique (la fiche TRV août 2024 est retirée).
- **MED-165** : `errors` exposé, `site_read = not errors` ; repli (3 kVA, BASE) uniquement
  si le PDF tombe : `used_fallback=True`, `site_read` faux, aucune ligne fermée.
- **Tests** : `tests/services/test_price_scrapers/test_llum_scraper.py` (8 tests :
  lecture des 2 sections, abonnements mensuels, prix saisonniers, identification par le
  titre, document étranger rejeté, source absente, repli), fixture PDF sous
  `tests/fixtures/llum/`. Validation live : `site_read=True`, `errors=[]`, 17 offres.
  `ruff check` vert sur les fichiers touchés.

## Future Improvements

1. Implement actual PDF parsing (currently using fallback for all)
2. Add more providers (Engie, Ekwateur, etc.)
3. Automated scraper URL health checks
4. Email notifications when scraping fails
5. Scraper execution scheduling (cron job)
6. Price change history tracking
