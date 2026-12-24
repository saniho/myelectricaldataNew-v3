# Urban Solar - Fournisseur d'électricité

**Fichier scraper**: `apps/api/src/services/price_scrapers/urbansolar_scraper.py`

## Description

Urban Solar publie ses tarifs particuliers en trois PDF, tous datés « Au 01/08/2026 » :

- `TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf` : offre **Essentielle SMB**, deux options
  (BASE et HEURES PLEINES / HEURES CREUSES) dans un même tableau.
- `TARIFS-BV-PARTICULIER-BASE.pdf` : offre **Stockage Virtuel**, option BASE.
- `TARIFS-BV-PARTICULIER-HPHC.pdf` : offre **Stockage Virtuel**, HEURES PLEINES / CREUSES.

Le scraper produit **34 offres** (9 + 8 + 9 + 8).

## URL source

| Document | URL | Type |
|----------|-----|------|
| Grille SMB particuliers | `https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf` | PDF |
| Grille BV particulier BASE | `https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-BV-PARTICULIER-BASE.pdf` | PDF |
| Grille BV particulier HP/HC | `https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-BV-PARTICULIER-HPHC.pdf` | PDF |

> L'URL du PDF **professionnel** (`TARIFS-SMB-PROFESSIONNELS-HP-HC-AOUT.pdf`) a été retirée
> de `scraper_urls` par migration : ce document ne publie que du **HT** (abonnement 6,50 €
> HT + part fixe d'acheminement séparée), incompatible avec la convention TTC du projet.
> S'il était reconfiguré en base, son contenu (« TARIFS PROFESSIONNELS », sans
> « TARIFS PARTICULIERS ») serait rejeté par l'identification → erreur, `site_read` faux,
> aucune fermeture.

## Convention de prix : TTC

Les PDFs particuliers publient **HT et TTC côte à côte** (colonnes `HT` / `TTC`,
sous-titres « ABONNEMENT (€/mois TTC) » et « Prix énergie (€/kWh) ») :

- **Abonnement** : valeur de la colonne `(€/mois TTC)`, publiée telle quelle.
- **Prix du kWh** : valeur **TTC** de la cellule (la plus élevée des deux, TTC = HT × TVA
  > HT toujours). Aucune conversion.

## Méthode de scraping

### Identification par le contenu, jamais par l'URL (leçon LLUM)

| Contenu du PDF | Type | Offres |
|----------------|------|--------|
| « TARIFS PARTICULIERS » sans « STOCKAGE VIRTUEL » | `smb` | SMB Base (9) + SMB HP/HC (8) |
| « STOCKAGE VIRTUEL » sans « CREUSES » | `bv_base` | BV Base (9) |
| « STOCKAGE VIRTUEL » + « CREUSES » | `bv_hphc` | BV HP/HC (8) |

Tout autre document (ex. le PDF professionnel) lève `ValueError` → source en erreur,
`site_read` reste faux (MED-165).

### Lecture positionnelle (pdfplumber, pas d'OCR)

1. **Puissances** : colonne `x` dédiée, mots entiers appartenant à
   `{3, 6, 9, 12, 15, 18, 24, 30, 36}` — toute valeur inconnue ou désordonnée lève
   `ValueError`.
2. **Abonnements** : colonne `(€/mois TTC)`, associée à la ligne de puissance la plus
   proche (tolérance 5 pt). Une puissance attendue sans abonnement dans une option BASE
   lève `ValueError` ; le **3 kVA absent des options HP/HC** est simplement écarté.
3. **Prix du kWh** : cellules fusionnées gérées par les **séparateurs horizontaux** de la
   colonne. Chaque cellule doit publier exactement deux prix (HT + TTC) ; le plus élevé
   est retenu. Cas particulier de la grille **BV Base** : la ligne `y=342.7` sépare deux
   cellules — **{3, 6} kVA → 0,2001 TTC** (0,1361 HTT) et **{9 → 36} kVA → 0,1985 TTC**
   (0,1348 HTT).
4. **Date de vigueur** : `Au 01/08/2026` → `valid_from = 2026-08-01`.

### Déduplication et erreurs

Clé de déduplication `(name, offer_type, power_kva)` : les deux options du PDF SMB ont des
noms distincts, pas de collision. Toute source inaccessible (HTTP ≠ 200) ou illisible
(titre absent, colonne vide, prix manquant, date illisible) est ajoutée à
`scraper.errors` et force `site_read = False` (MED-165). Le repli sur la grille connue ne
prouve rien du site et ne ferme aucune ligne.

## Types d'offres

| Offre | Type | Puissances | valid_from |
|-------|------|-----------|------------|
| Urban Solar SMB Base | `BASE` | 3 → 36 kVA (9) | 01/08/2026 |
| Urban Solar SMB HP/HC | `HC_HP` | 6 → 36 kVA (8) | 01/08/2026 |
| Urban Solar BV Base | `BASE` | 3 → 36 kVA (9) | 01/08/2026 |
| Urban Solar BV HP/HC | `HC_HP` | 6 → 36 kVA (8) | 01/08/2026 |

## Grilles produites (fixtures du 01/08/2026)

### Essentielle SMB — option BASE (9 puissances)

| kVA | Abonnement (€/mois TTC) | kWh TTC |
|-----|------------------------|---------|
| 3 | 12,17 | 0,2180 |
| 6 | 15,95 | 0,2180 |
| 9 | 20,02 | 0,2180 |
| 12 | 23,94 | 0,2180 |
| 15 | 27,62 | 0,2180 |
| 18 | 31,41 | 0,2180 |
| 24 | 39,49 | 0,2180 |
| 30 | 46,92 | 0,2180 |
| 36 | 54,41 | 0,2180 |

### Essentielle SMB — HP/HC (8 puissances, 3 kVA non publié)

| kVA | Abonnement (€/mois TTC) | HP TTC | HC TTC |
|-----|------------------------|--------|--------|
| 6 | 16,18 | 0,2377 | 0,1750 |
| 9 | 20,35 | 0,2377 | 0,1750 |
| 12 | 24,96 | 0,2377 | 0,1750 |
| 15 | 29,75 | 0,2377 | 0,1750 |
| 18 | 34,55 | 0,2377 | 0,1750 |
| 24 | 44,14 | 0,2377 | 0,1750 |
| 30 | 53,73 | 0,2377 | 0,1750 |
| 36 | 63,32 | 0,2377 | 0,1750 |

### Stockage Virtuel — BASE (9 puissances, deux cellules d'énergie)

| kVA | Abonnement (€/mois TTC) | kWh TTC |
|-----|------------------------|---------|
| 3 | 13,31 | 0,2001 |
| 6 | 17,08 | 0,2001 |
| 9 | 21,15 | 0,1985 |
| 12 | 25,07 | 0,1985 |
| 15 | 28,75 | 0,1985 |
| 18 | 32,54 | 0,1985 |
| 24 | 40,62 | 0,1985 |
| 30 | 48,05 | 0,1985 |
| 36 | 55,54 | 0,1985 |

### Stockage Virtuel — HP/HC (8 puissances, 3 kVA non publié)

| kVA | Abonnement (€/mois TTC) | HP TTC | HC TTC |
|-----|------------------------|--------|--------|
| 6 | 17,31 | 0,2142 | 0,1589 |
| 9 | 21,48 | 0,2142 | 0,1589 |
| 12 | 26,09 | 0,2142 | 0,1589 |
| 15 | 30,88 | 0,2142 | 0,1589 |
| 18 | 35,68 | 0,2142 | 0,1589 |
| 24 | 45,27 | 0,2142 | 0,1589 |
| 30 | 54,86 | 0,2142 | 0,1589 |
| 36 | 64,45 | 0,2142 | 0,1589 |

## Données de fallback

Si aucune grille n'est lue, une seule grille connue est retournée (SMB BASE 3 kVA,
abonnement 12,17 € TTC, kWh 0,2180 TTC) : `used_fallback = True` et `site_read` reste
**faux**.

## Migration

`apps/api/migrations/update_urbansolar_scraper_urls.py` : retire l'URL du PDF professionnel
de `scraper_urls` (SQLAlchemy pur, compatible PostgreSQL et SQLite ; `downgrade` restaure
l'URL en 2e position). Ne touche pas aux autres URLs si l'admin les a personnalisées.

## Tests

`apps/api/tests/services/test_price_scrapers/test_urbansolar_scraper.py` (11 tests :
lecture des 3 grilles, césure BV Base, 34 offres, identification par le contenu, prix TTC,
PDF pro rejeté, `fetch_offers` live, source absente, repli sans conclusion, URL pro
reconfigurée), fixtures PDF sous `apps/api/tests/fixtures/urbansolar/`.
