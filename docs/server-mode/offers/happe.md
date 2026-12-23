# Happ-e - Fournisseur d'électricité

**Fichier scraper**: `apps/api/src/services/price_scrapers/happe_scraper.py`

## Description

Happ-e (marque du groupe Engie) propose l'offre fixe « Électricité happ-e 1 an ». Le
scraper lit les **deux PDFs officiels** qui publient la même grille tarifaire, en
respectant la convention de prix du reste de la base : **abonnement mensuel TTC et prix
d'énergie TTC, fourniture + acheminement compris**.

## URLs sources

| Document | URL | Type |
|----------|-----|------|
| Fiche descriptive standardisée | `https://happ-e.fr/content/dam/happe-public/pdf/fiche_descriptive_offre_électricité_fixe_happ-e.pdf` | PDF |
| Annexe prix (grille tarifaire) | `https://happ-e.fr/content/dam/happe-public/pdf/grille_tarifaire.pdf` | PDF |

> **Note réseau** : `happ-e.fr` répond HTTP 403 aux clients sans profil de navigateur. Le
> scraper envoie donc un `User-Agent` de navigateur (`BROWSER_HEADERS`), ce qui suffit à
> lire les deux PDFs (les mêmes fichiers sont aussi servis par `particuliers.engie.fr`).

## Convention de prix : fourniture + acheminement (TURPE CU4)

Les deux PDFs publient **deux parts distinctes** du prix payé par le client :

1. la **fourniture** — abonnement annuel HTT/TTC identique pour toutes les puissances
   (36,96 / 44,35 €/an) et prix du kWh HTT/TTC (comptage simple, puis HP/HC) ;
2. l'**acheminement TURPE - courte utilisation à 4 plages temporelles (CU4)** — part fixe
   annuelle par puissance (3 kVA : 98,05 € … 36 kVA : 572,58 € en TTC) et part variable
   par kWh (HPH, HCH, HPB, HCB, chacune en HTT puis TTC ; saison haute = novembre→mars).

Tous les particuliers Linky sont facturés en CU4, **y compris en option Base** : les FTA
non saisonnalisées ont disparu au 01/08/2024 pour les compteurs communicants (délibération
CRE 2024-42). C'est aussi la forme « tout compris » que la base publie pour les autres
fournisseurs — Urban Solar écrit « Inclus dans l'abonnement : part fixe d'acheminement »,
LLUM « les prix incluent la fourniture et l'acheminement », Alpiq et Ekwateur reprennent les
abonnements du TRV, qui embarquent le TURPE. Le scraper additionne donc les deux parts :

```
subscription_price = (fourniture TTC annuelle + part fixe CU4 TTC) / 12   # EUR/mois TTC
base_price         = fourniture CS TTC + pond(HPH, HPB)                   # EUR/kWh TTC
hp_price           = fourniture HP TTC + pond(HPH, HPB)
hc_price           = fourniture HC TTC + pond(HCH, HCB)
```

où `pond(haut, bas) = (151/365) × haut + (214/365) × bas` — la saison haute
(novembre→mars, 151 jours) pèse sur la part variable. Les classes HPH/HPB servent l'offre
Base, toutes ses heures étant des « heures pleines ».

**Contrôle croisé** : les abonnements obtenus (11,87 €/mois en 3 kVA → 51,41 € en 36 kVA)
sont **identiques** à ceux que Selectra publie pour les 9 puissances. Le kWh Base ressort à
0,28252 € contre 0,2845 € chez Selectra (écart de 0,7 %, poids de saison 151/365 ici contre
~161/365 chez le comparateur).

## Méthode de scraping

### Lecture des deux PDFs (pdfplumber, pas d'OCR)

- **Page de l'offre** : la page qui porte à la fois `Comptage Simple`, `Comptage Heures
  Pleines` et `Prix en €/kWh` (cela exclut la page VERTELEC+ et les pages TURPE).
- **Sections** : `Comptage Simple` → option `BASE`, `Comptage Heures Pleines` → option
  `HC_HP`, fin de section à `Grille acheminement` / `Choisir happ-e`.
- **Abonnement** : rangées `puissance HTT TTC` (regex `^(\d{1,2})\s+(\d+,\d{2})\s+(\d+,\d{2})`).
  Les deux colonnes sont remises dans l'ordre croissant : la fiche descriptive coupe la
  rangée 36 kVA sur deux lignes (« 36 44,35 » puis « 36,96 »).
- **Puissances** : présentes dans {3, 6, 9, 12, 15, 18, 24, 30, 36}, sinon la source est
  comptée en erreur.
- **Prix d'énergie** : valeurs à 5 décimales de la section, dédoublonnées (les cellules
  fusionnées répètent leur prix) — 2 valeurs en Base, 4 en HP/HC. Chaque paire HTT/TTC est
  contrôlée (TTC > HTT, rapport dans la bande de taxes).
- **Acheminement** : section TURPE choisie par titre exact « … - COURTE UTILISATION »
  (la grille MOYENNE est exclue), 8 prix = HPH, HCH, HPB, HCB en HTT puis TTC.
- **Date de vigueur** : `vigueur au 01/12/2026` ou `vigueur au 1er Décembre 2026` →
  `valid_from`.

### Déduplication et erreurs

Les deux documents publient la même grille : une seule offre par
`(name, offer_type, power_kva)` est conservée. Toute source inaccessible (HTTP ≠ 200) ou
illisible (page absente, puissance manquante, date illisible) est ajoutée à `scraper.errors`
et force `site_read = False` (MED-165 : une lecture incomplète ne prouve rien sur l'absence
d'une ligne). Aucune ligne n'est fermée sur ce passage.

## Types d'offres

| Offre | Type | Puissances | Prix énergie |
|-------|------|-----------|--------------|
| Électricité happ-e 1 an - Option Base | `BASE` | 3 → 36 kVA (9) | 0,28252 €/kWh |
| Électricité happ-e 1 an - Heures Pleines/Heures Creuses | `HC_HP` | 6 → 36 kVA (8) | HP 0,29029, HC 0,24318 €/kWh |

L'option HC/HP n'est pas publiée en 3 kVA.

## Grilles produites (validation live du 23/12/2026)

| kVA | Abonnement (€/mois TTC) | Base (€/kWh) | HP (€/kWh) | HC (€/kWh) |
|-----|------------------------|--------------|------------|------------|
| 3 | 11,87 | 0,28252 | — | — |
| 6 | 15,46 | 0,28252 | 0,29029 | 0,24318 |
| 9 | 19,06 | 0,28252 | 0,29029 | 0,24318 |
| 12 | 22,65 | 0,28252 | 0,29029 | 0,24318 |
| 15 | 26,25 | 0,28252 | 0,29029 | 0,24318 |
| 18 | 29,84 | 0,28252 | 0,29029 | 0,24318 |
| 24 | 37,03 | 0,28252 | 0,29029 | 0,24318 |
| 30 | 44,22 | 0,28252 | 0,29029 | 0,24318 |
| 36 | 51,41 | 0,28252 | 0,29029 | 0,24318 |

Validation live : `site_read=True`, `errors=[]`, `used_fallback=False`, 17 grilles
(9 BASE + 8 HC_HP), `valid_from = 2026-12-01`.

## Données de fallback

Si les **deux** PDFs sont injoignables, une seule grille connue est retournée
(`FALLBACK_SUBSCRIPTION = 11,87`, `FALLBACK_BASE_PRICE = 0,28252`, 3 kVA) :
`used_fallback = True` et `site_read` reste **faux** — un repli ne prouve rien du site et ne
ferme aucune ligne.

## Tests

`apps/api/tests/services/test_price_scrapers/test_happe_scraper.py` (fixtures sous
`apps/api/tests/fixtures/happe/`) : lecture complète des deux PDFs, déduplication,
formules d'abonnement et d'énergie, profil de navigateur, source absente, PDF invalide et
repli sans conclusion.
