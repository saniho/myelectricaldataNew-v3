# Primeo Energie

**Fichier scraper**: `apps/api/src/services/price_scrapers/primeo_scraper.py`

## Description

Primeo Energie ne vend plus qu'une offre aux particuliers : **Offre Fixe Sereine**, un prix bloqué jusqu'au 31/07/2029, applicable à partir du 04/11/2026 (jusqu'à 36 kVA en Linky). Le scraper vérifie que la grille tarifaire officielle est toujours en ligne et produit les 18 grilles de prix (BASE et HC/HP) à partir d'un relevé manuel daté.

## URL Source

| Offre | URL | Type |
|-------|-----|------|
| Offre Fixe Sereine | `https://particuliers.primeo-energie.fr/wp-content/uploads/GT-FD_Offre-Fixe-Sereine.pdf` | PDF |

L'URL est stockée en base (`energy_providers.scraper_urls`, éditable depuis l'admin) et l'URL du code sert de repli si celle de la base est morte.

## Types d'offres

| Offre | Type | Description |
|-------|------|-------------|
| Offre Fixe Sereine - Base | `BASE` | Prix bloqué jusqu'au 31/07/2029, applicable depuis le 04/11/2026 |
| Offre Fixe Sereine - HC/HP | `HC_HP` | Idem, option heures creuses/pleines |

## Methode de scraping

### Verification de la grille (PDF)

```python
async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
    response = await client.get(pdf_url)
```

Le PDF est téléchargé (avec vérification SSL) pour confirmer qu'il existe encore (`HTTP 200` + en-tête `%PDF`) et pour renseigner `offer_url` des offres.

### Prix : relevé manuel (`FALLBACK_PRICES`)

**Le tableau de prix de la grille est publié en image** : `pdfminer` n'en extrait aucun texte. Les prix viennent donc de `FALLBACK_PRICES`, un relevé manuel daté du 2026-12-15 sur le PDF, qui EST la source de vérité (et non un simple repli) — il est intégralement vérifié par `tests/services/test_price_scrapers/test_primeo_scraper.py`.

`used_fallback` est donc toujours vrai pour ce fournisseur ; `fallback_reason` distingue « grille en ligne, tableau en image, prix relevés manuellement » de « grille inaccessible ».

> **Historique** : l'ancienne grille « Fixe -20% » avait une URL retirée du site (HTTP 404) et son parseur embarquait des valeurs de prix codées en dur : chaque rafraîchissement « réussissait » avec les prix de 2025 et régénérait 17 lignes fantômes d'un nom retiré de la commercialisation. Ces lignes sont fermées (`closure_reason = 'superseded'`) par la migration `20261215_1000_d4e5f6a7b8c9_close_primeo_phantom`, qui met aussi à jour l'URL de scraping en base. Le scraper ne fabrique plus aucune offre à partir de valeurs codées en dur dans un parseur.

## Offres retirees de la commercialisation

Règle de fermeture : une offre est fermée si elle n'est plus disponible sur le site du fournisseur, ou si la date de fin de souscription annoncée dans ses conditions est dépassée. Le site Priméo ne commercialise plus qu'Offre Fixe Sereine (accueil, pages, CGV, tunnel de souscription) :

| Ligne | État des grilles | Critère |
|-------|------------------|---------|
| Fixe Eco -15% (17) | les deux PDF en HTTP 404, aucune URL de remplacement | absente du site |
| Essentielle Verte (18) | grille encore en ligne (200), sans référencement commercial | absente du site |
| Fidélité Verte (5) | idem | absente du site |

Aucune date de fin de souscription n'existe dans leurs documents (grilles, fiches descriptives « sans engagement », CGV) : seule la non-disponibilité sur le site est retenue. La migration `20261215_1200_e5f6a7b8c9d0_withdraw_primeo_offers` ferme ces 40 grilles (`valid_to` + `closure_reason = 'withdrawn'`, `is_active` intact), affiché « retirées du site » au catalogue. Aucun scraper ne les produit plus (derniers relevés : Essentielle au 08/10/2026, Fidélité et Fixe ECO au 05/02/2026) : contrairement à l'offre fantôme, rien ne peut les régénérer.

## Puissances supportees

3, 6, 9, 12, 15, 18, 24, 30, 36 kVA (BASE et HC/HP, le 3 kVA est disponible en heures creuses/pleines depuis cette grille).

## Donnees de relevé (prix TTC, 2026-12-15)

Prix bloqués jusqu'au 31/07/2029, hors évolution des taxes. Abonnement mensuel :

| Puissance | BASE (abonnement / kWh) | HC/HP (abonnement / HP / HC) |
|-----------|------------------------|------------------------------|
| 3 kVA | 16.31 € / 0.2475 € | 21.16 € / 0.2559 € / 0.2053 € |
| 6 kVA | 21.62 € / 0.2475 € | 21.62 € / 0.2559 € / 0.2053 € |
| 9 kVA | 27.35 € / 0.2464 € | 27.35 € / 0.2559 € / 0.2053 € |
| 12 kVA | 32.83 € / 0.2464 € | 32.83 € / 0.2559 € / 0.2053 € |
| 15 kVA | 38.00 € / 0.2464 € | 38.00 € / 0.2559 € / 0.2053 € |
| 18 kVA | 43.32 € / 0.2464 € | 43.33 € / 0.2559 € / 0.2053 € |
| 24 kVA | 54.68 € / 0.2464 € | 54.68 € / 0.2559 € / 0.2053 € |
| 30 kVA | 65.09 € / 0.2464 € | 65.11 € / 0.2559 € / 0.2053 € |
| 36 kVA | 75.61 € / 0.2464 € | 75.61 € / 0.2559 € / 0.2053 € |

`valid_from` des offres : 04/11/2026 00:00 Europe/Paris (2026-11-03 23:00 UTC) — la grille est datée, pas au premier du mois courant.

## Validation

- Champs requis presents
- Prix de souscription > 0
- Puissance valide dans [3, 6, 9, 12, 15, 18, 24, 30, 36]

## Notes

- Prix bloqués jusqu'au 31/07/2029
- Relevé manuel à mettre à jour à chaque changement de grille (date dans l'en-tête de `FALLBACK_PRICES`, `CHANGELOG_SCRAPERS.md`)
- « Hiver Serein » est une opération prime du site, pas une offre tarifaire : elle n'apparaît pas dans le catalogue
