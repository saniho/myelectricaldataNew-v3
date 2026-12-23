# Plenitude - Fournisseur d'électricité

**Fichier scraper**: `apps/api/src/services/price_scrapers/plenitude_scraper.py`

## Description

Plenitude (ex-Eni) publie deux offres d'électricité à prix fixe 12 mois, en fichier PDF
distinct :

| Offre | URL | Type |
|-------|-----|------|
| **Pleniweb 1 an** (souscription en ligne) | `https://www.eniplenitude.fr/content/dam/plenitude-fr/documents/pages-offres/offre-pleniweb/offre-pleniweb_1an_elec.pdf` | PDF |
| **Plenifix 1 an** | `https://www.eniplenitude.fr/content/dam/plenitude-fr/documents/pages-offres/offre-plenifix-1-an/offre-plenifix_1an_elec.pdf` | PDF |

Les deux URLs sont celles de `scraper_urls` en base (identiques aux valeurs par défaut).

## Convention de prix : grille « tout compris », abonnement annuel converti en mensuel

La grille est publiée avec un **abonnement annuel** (`€/an`, colonnes HT puis TTC) et des
prix d'énergie au kWh. La note (5) du document indique : *« l'abonnement inclut la
Contribution Tarifaire d'Acheminement (CTA), l'ensemble étant soumis à la TVA au taux de
20 % ; le prix du kWh inclut l'accise sur l'électricité (TICFE/CSPE) »* — l'**acheminement
est donc déjà compris**, comme pour les autres fournisseurs de la base (« prix fixe tout
compris » aux mots de Plenitude). Aucune addition n'est faite, seule la conversion
d'unité :

```
subscription_price = abonnement_annuel_TTC / 12   # EUR/mois TTC
base_price         = prix_kWh_Base_TTC            # EUR/kWh TTC
hp_price, hc_price = prix_kWh_HP_TTC, prix_kWh_HC_TTC
```

Contrôle croisé : les valeurs obtenues (3 kVA → 14,53 €/mois et 0,18373 €/kWh) sont
identiques à celles publiées par Selectra, LesFurets et fournisseurenergie.fr, qui
comparent directement l'abonnement Plenitude à l'abonnement EDF Tarif Bleu (12,13 €/mois
en 3 kVA) — les deux incluent l'acheminement.

## Méthode de scraping

### Lecture du tableau (pdfplumber, pas d'OCR)

1. **Titre** : `Offre de fourniture d'électricité Pleniweb|Plenifix` → offre identifiée
   **par le contenu du document, jamais par l'URL** (un lien personnalisé en base ne peut
   pas faire passer une grille pour une autre offre).
2. **Date de grille** : `souscription du 01/10/2026 au …` → `valid_from` (début de la
   fenêtre, en UTC).
3. **Lignes** : `^(\d{1,2})\s+kVA\s+…` puis extraction des nombres français de la ligne
   (séparateur de millaires accepté). Deux structures possibles :
   - **10 valeurs** : `abo_HT abo_TTC base_HT base_TTC aboHC_HT aboHC_TTC HP_HT HP_TTC
     HC_HT HC_TTC` → grilles `BASE` **et** `HC_HP` ;
   - **4 valeurs** (pas de colonnes HP/HC à cette puissance) → grille `BASE` seule.
4. **Contrôles** : les 9 puissances doivent être présentes, chaque paire HT/TTC doit
   respecter la bande de taxes attendue (abonnement ×1,2 à ×1,5 ; énergie ×1,35 à ×1,7),
   l'abonnement mensuel doit rester dans 5–100 €. Sinon `ValueError` → source comptée en
   erreur.

L'ancien parsing agrégait les nombres de la ligne en un seul (`float('134.64174.360…')`)
et échouait donc **à chaque passage** : le scraper retombait sur son repli (1 grille), ce
qui laissait les 17 autres grilles sans mise à jour.

### Déduplication et erreurs

Les deux documents nomment leurs offres différemment : les offres sont dédupliquées par
`(name, offer_type, power_kva)`. Toute source inaccessible (HTTP ≠ 200) ou illisible est
ajoutée à `scraper.errors` et force `site_read = False` (MED-165) : aucune ligne n'est
fermée sur ce passage.

## Types d'offres

| Offre | Type | Puissances | Prix énergie |
|-------|------|-----------|--------------|
| Pleniweb 1 an - Option Base | `BASE` | 3 → 36 kVA (9) | 0,18373 (3-6 kVA), 0,18233 (9-36) €/kWh |
| Pleniweb 1 an - Heures Pleines/Heures Creuses | `HC_HP` | 3 → 36 kVA (9) | HP 0,19648, HC 0,14669 €/kWh |
| Plenifix 1 an - Option Base | `BASE` | 3 → 36 kVA (9) | 0,20659 (3-6 kVA), 0,20497 (9-36) €/kWh |
| Plenifix 1 an - Heures Pleines/Heures Creuses | `HC_HP` | 6 → 36 kVA (8) | HP 0,22133, HC 0,16379 €/kWh |

> **Note** : le 3 kVA de Plenifix n'a pas de colonnes HP/HC dans la grille (« Non
> proposé » chez les comparateurs) : la grille `HC_HP` n'est pas produite à cette
> puissance, l'absence est publiée et non supposée.

## Grilles produites (validation live du 23/12/2026)

| Offre | kVA | Abonnement (€/mois TTC) | Base (€/kWh) | HP (€/kWh) | HC (€/kWh) | valid_from |
|-------|-----|------------------------|--------------|------------|------------|------------|
| Pleniweb 1 an (BASE) | 3 → 36 | 14,53 → 56,81 | 0,18373 / 0,18233 | — | — | 01/10/2026 |
| Pleniweb 1 an (HC_HP) | 3 → 36 | 14,53 → 56,81 | — | 0,19648 | 0,14669 | 01/10/2026 |
| Plenifix 1 an (BASE) | 3 → 36 | 14,53 → 56,81 | 0,20659 / 0,20497 | — | — | 01/12/2026 |
| Plenifix 1 an (HC_HP) | 6 → 36 | 18,26 → 56,81 | — | 0,22133 | 0,16379 | 01/12/2026 |

Validation live : `site_read=True`, `errors=[]`, `used_fallback=False`, **35 grilles**
(18 Pleniweb + 17 Plenifix).

## Données de fallback

Si les **deux** PDFs sont injoignables, une seule grille connue est retournée
(`FALLBACK_SUBSCRIPTION = 14,53`, `FALLBACK_BASE_PRICE = 0,18373`, Pleniweb 3 kVA) :
`used_fallback = True` et `site_read` reste **faux** — un repli ne prouve rien du site et
ne ferme aucune ligne.

## Tests

`apps/api/tests/services/test_price_scrapers/test_plenitude_scraper.py` (fixtures sous
`apps/api/tests/fixtures/plenitude/`) : lecture complète des deux grilles, conversion de
l'abonnement, identification par le titre, document étranger rejeté, source absente et
repli sans conclusion.
