# OHM - Fournisseur d'Electricité

**Fichier scraper**: `apps/api/src/services/price_scrapers/ohm_scraper.py`

## Description

OHM Energie est un fournisseur d'électricité. Les tarifs sont lus directement depuis les
grilles tarifaires PDF publiques de `ohm-energie.com` (prix **TTC**, en centimes d'euros sur
les documents, convertis en €/kWh). Aucun OCR n'est utilisé.

## Découverte des grilles (automatique, sans intervention manuelle)

Chaque grille est publiée à l'URL `https://ohm-energie.com/grilles/elec/YYYY/MM/ELEC-<slug>.pdf`.

1. Les pages d'offre (défaut `https://ohm-energie.com/offre/electricite`, ou `scraper_urls` en
   base) livrent les liens `/grilles/elec/*.pdf`, y compris les slugs inconnus du catalogue
   (nouveaux produits).
2. Chaque slug — connu du catalogue ou découvert — est sondé mois par mois, du plus récent au
   plus ancien (fenêtre 24 mois, requête HEAD, HTTP 200 = retenu). Le sondage est nécessaire
   car la page d'offre sert parfois une grille antérieure et ne liste pas toutes les offres.
3. Garde-fou : si le sondage retrouve 0 ou moins de la moitié des slugs du catalogue, le site
   est considéré non lu (`site_read` faux) et aucune ligne n'est fermée (évite une fermeture
   de masse en cas d'indisponibilité temporaire).

## Types d'offres et mapping slug

| Slug PDF | Offre (nom) | Types de grille |
|----------|-------------|-----------------|
| `ELEC-Classique` | Classique | `BASE`, `HC_HP` |
| `ELEC-EXTRA_ECO` | Extra Eco | `BASE`, `HC_HP` |
| `ELEC-PremiOhm` | Premi'Ohm | `BASE`, `HC_HP` |
| `ELEC-Serenite_Fixe_1an` | Sérénité Fixe 1 an | `BASE`, `HC_HP` |
| `ELEC-Serenite_Fixe_2ans` | Sérénité Fixe 2 ans | `BASE`, `HC_HP` |
| `ELEC-weekend_fixe` | Week-end | `HC_NUIT_WEEKEND` |
| `ELEC-OhmSaisons` | Ohm Saisons | `SEASONAL` |
| `ELEC-OhmSaisons_2027` | Ohm Saisons (2027) | `SEASONAL` (rasterisée) |
| `ELEC-Prix_Reserve` | Prix Réservé | `BASE`, `HC_HP` |

Un slug inconnu du catalogue est traité comme une nouvelle offre : son nom dérive du slug
(title-case) et sa grille est publiée telle quelle.

## Méthode de scraping

### Parsing PDF positionnel (pdfplumber, pas d'OCR)

Sur chaque page, une grille tarifaire se reconnaît à son en-tête : une ligne portant au moins
deux paires `HTT`/`TTC` (abonnement puis prix d'énergie). La colonne de puissance est la
série d'entiers 3..36 alignés à gauche de l'en-tête. Chaque paire HTT/TTC donne une colonne
de prix : seule la valeur **TTC** (colonne de droite) est retenue.

Le nombre de colonnes de prix détermine le type d'offre :
- 1 colonne → `BASE`
- 2 colonnes → `HC_HP` (HP, HC)
- 3 colonnes → `HC_NUIT_WEEKEND` (HP semaine, HC semaine, WE ; le WE vaut les deux)
- 4 colonnes → `SEASONAL` (hiver HP, hiver HC, été HP, été HC, ordre relu dans les en-têtes)

Une cellule fusionnée publie son prix une fois, centré sur le bloc de lignes qu'elle couvre :
les prix sont répartis en blocs contigus par programmation dynamique (minimisant la distance
centre du prix / centre du bloc). Les traits de cellule ne suffisent pas (lignes de zèbre
traversant la colonne des prix).

### Grille publiée mais non extractible

Si la page tableau est rasterisée (ex. `ELEC-OhmSaisons_2027`) ou la mise en page inconnue,
la ligne attendue est déclarée dans `BasePriceScraper.unreadable_lines`. La détection de
retrait (`_process_withdrawal_detection`) ne conclut ni en présence ni en absence pour ces
lignes : une grille qu'on ne sait pas lire n'est pas une grille retirée.

## Puissances supportées

3, 4, 5, …, 36 kVA (toutes les puissances de 3 à 36, selon la grille).

## Grilles produites (validation live du 22/12/2026)

| Offre | Type | kVA | Abonnement TTC | Prix énergie TTC |
|-------|------|-----|----------------|------------------|
| Classique | BASE | 3..36 | 11,04 → 49,13 € | 0,2001 (3-8 kVA), 0,1985 (9-36 kVA) €/kWh |
| Classique | HC_HP | 4..36 | 13,28 → 50,25 € | HP 0,2142, HC 0,1589 €/kWh |
| Extra Eco | BASE | 3..36 | 11,79 → 51,91 € | 0,1940 €/kWh |
| Extra Eco | HC_HP | 4..36 | 13,74 → 52,72 € | HP 0,2065, HC 0,1579 €/kWh |
| Premi'Ohm | BASE | 3..36 | 12,15 → 53,89 € | 0,2324 €/kWh |
| Premi'Ohm | HC_HP | 4..36 | 14,61 → 55,01 € | HP 0,2506, HC 0,1821 €/kWh |
| Sérénité Fixe 1 an | BASE | 3..36 | 11,04 → 49,13 € | 0,2001 (3-5 kVA), 0,2251 (6-36 kVA) €/kWh |
| Sérénité Fixe 1 an | HC_HP | 4..36 | 13,28 → 50,25 € | HP 0,2448, HC 0,1778 €/kWh |
| Sérénité Fixe 2 ans | BASE | 3..36 | 12,15 → 53,89 € | 0,2285 €/kWh |
| Sérénité Fixe 2 ans | HC_HP | 4..36 | 14,61 → 55,01 € | HP 0,2469, HC 0,1803 €/kWh |
| Week-end | HC_NUIT_WEEKEND | 3..36 | 12,46 → 55,97 € | HP/HC 0,2650/0,1737, WE 0,1737 €/kWh |
| Ohm Saisons | SEASONAL | 3..36 | 12,80 → 57,40 € | hiver HP 0,2887, hiver HC 0,2167, été HP 0,2059, été HC 0,1567 €/kWh |
| Prix Réservé | BASE | 3..36 | 12,15 → 53,89 € | 0,1805 (3-6 kVA), 0,1870 (7-36 kVA) €/kWh |
| Prix Réservé | HC_HP | 4..36 | 14,61 → 55,01 € | HP 0,2027, HC 0,1485 €/kWh |

> **Note** : `Ohm Saisons` (2027) a sa page tableau rasterisée → non extractible sans OCR.
> Déclarée dans `unreadable_lines` : pas de fermeture à tort, la grille 2026 reste active.

## Détection automatique de retrait

Quand le site a été lu en totalité (`site_read` vrai), chaque ligne de produit (nom +
`offer_type`) active en base mais absente du scraping voit son `miss_count` incrémenté (une
absence par jour max). À 3 absences consécutives, toutes les grilles de la ligne sont fermées
(`closure_reason="withdrawn"`). Une ligne qui réapparaît est réouverte.

Les lignes dans `unreadable_lines` ne sont ni comptées ni fermées ce passage.

## Données de fallback

Aucune : si le scraping échoue totalement, aucune offre n'est retournée et aucune ligne n'est
fermée ce passage.
