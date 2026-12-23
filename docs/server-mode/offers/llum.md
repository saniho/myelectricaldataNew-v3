# LLUM energie - Fournisseur d'électricité

**Fichier scraper**: `apps/api/src/services/price_scrapers/llum_scraper.py`

## Description

LLUM energie publie une grille tarifaire unique pour les particuliers (compteurs LINKY
communicants), à compter du 1er décembre 2026. Le scraper lit le PDF officiel
`grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf` (une seule page, deux
sections).

## URL source

| Document | URL | Type |
|----------|-----|------|
| Grille tarifaire combinée | `https://www.llum.fr/hubfs/grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf` | PDF |

> L'ancienne seconde URL (fiche TRV août 2024) ne publie pas de grille et a été retirée de
> `scraper_urls` par migration : elle forçait une lecture partielle (`site_read` faux) à
> chaque passage.

## Convention de prix : « tout compris », abonnement mensuel TTC

Le bloc « Taxes » du PDF indique : *« Les prix incluent la fourniture et l'acheminement
de l'énergie électrique. »* L'abonnement est déjà publié en **€/mois TTC** (pas de
conversion annuelle → mensuelle), et les prix du kWh sont en **€/kWh TTC**. Aucune
addition d'acheminement n'est nécessaire.

## Méthode de scraping

### Lecture par section (pdfplumber, pas d'OCR)

La page contient deux sections, identifiées par leur titre (jamais par l'URL) :

1. **Offre BASE (CU4)** — 9 puissances (3 → 36 kVA)
2. **Offre HEURES PLEINES / HEURES CREUSES (MU4)** — 8 puissances (6 → 36 kVA ; le 3 kVA
   n'a pas de colonnes HP/HC)

Pour chaque section :

- **Abonnement** : lignes `puissance HT TTC` (regex `^(\d{1,2})\s+(\d+,\d{2})\s+(\d+,\d{2})`).
  La valeur TTC est l'abonnement mensuel TTC publié directement.
- **Prix saisonniers** : 8 nombres à 5 décimales sur la ligne de puissance 15 kVA
  (cellules fusionnées) : `HPH_HT HPH_TTC HCH_HT HCH_TTC HPB_HT HPB_TTC HCB_HT HCB_TTC`.
  Les valeurs TTC sont aux indices impairs.
- **Date de vigueur** : `à compter du 1er décembre 2026` → `valid_from = 2026-12-01`.

### Type d'offre : SEASONAL

Chaque grille produit des offres `SEASONAL` avec :

| Champ | Signification |
|-------|---------------|
| `hp_price_winter` | HP saison haute (hiver, 01/11 → 31/03), TTC |
| `hc_price_winter` | HC saison haute (hiver), TTC |
| `hp_price_summer` | HP saison basse (été, 01/04 → 31/10), TTC |
| `hc_price_summer` | HC saison basse (été), TTC |
| `base_price` | `None` (pas de prix Base unique pour une offre saisonnière) |

### Déduplication et erreurs

Les deux sections ont des noms d'offre différents : pas de déduplication entre elles.
Toute source inaccessible (HTTP ≠ 200) ou illisible (section absente, puissance
manquante, date illisible) est ajoutée à `scraper.errors` et force `site_read = False`
(MED-165). Le repli sur la grille connue (3 kVA, BASE) ne prouve rien du site et ne
ferme aucune ligne.

## Types d'offres

| Offre | Type | Puissances | valid_from |
|-------|------|-----------|------------|
| Offre BASE (CU4) - Compteurs LINKY communicants | `SEASONAL` | 3 → 36 kVA (9) | 01/12/2026 |
| Offre HEURES PLEINES / HEURES CREUSES (MU4) - Compteurs LINKY communicants | `SEASONAL` | 6 → 36 kVA (8) | 01/12/2026 |

## Grilles produites (validation live du 23/12/2026)

### BASE (CU4) — 9 puissances

| kVA | Abonnement (€/mois TTC) | HP hiver | HC hiver | HP été | HC été |
|-----|------------------------|----------|----------|--------|--------|
| 3 | 12,13 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 6 | 15,86 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 9 | 19,88 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 12 | 23,76 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 15 | 27,40 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 18 | 31,14 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 24 | 39,14 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 30 | 46,47 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |
| 36 | 53,88 | 0,27776 | 0,23420 | 0,20564 | 0,19953 |

### HEURES PLEINES / HEURES CREUSES (MU4) — 8 puissances

| kVA | Abonnement (€/mois TTC) | HP hiver | HC hiver | HP été | HC été |
|-----|------------------------|----------|----------|--------|--------|
| 6 | 15,86 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 9 | 19,88 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 12 | 23,76 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 15 | 27,40 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 18 | 31,14 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 24 | 39,14 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 30 | 47,67 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |
| 36 | 56,28 | 0,29244 | 0,19876 | 0,22584 | 0,16636 |

Validation live : `site_read=True`, `errors=[]`, `used_fallback=False`, **17 offres**.

## Données de fallback

Si le PDF est injoignable, une seule grille connue est retournée (3 kVA, BASE,
`hp_price_winter=0,27776`, etc.) : `used_fallback = True` et `site_read` reste **faux**.

## Migration

`apps/api/migrations/update_llum_scraper_url.py` : remplace `scraper_urls` de LLUM par
l'URL combine unique (la fiche TRV août 2024 est retirée).

## Tests

`apps/api/tests/services/test_price_scrapers/test_llum_scraper.py` (8 tests : lecture des
deux sections, abonnements mensuels, prix saisonniers, identification par le titre,
document étranger rejeté, source absente, repli), fixture PDF sous
`apps/api/tests/fixtures/llum/`.
