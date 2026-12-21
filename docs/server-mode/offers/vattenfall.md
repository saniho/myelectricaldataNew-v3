# Vattenfall - Marque retirée (plus de scraper)

**Fichier scraper** : supprimé (`apps/api/src/services/price_scrapers/vattenfall_scraper.py`)

## Pourquoi ce fournisseur n'est plus rafraîchi

Vattenfall a **cessé de vendre de l'électricité et du gaz aux particuliers en France
depuis le 1er juillet 2026** :

- accord de cession signé le **13/02/2026** avec Alterna énergie (groupe Sorégies) ;
- autorisé par l'Autorité de la concurrence le **09/03/2026** (décision n° 26-DCC-66) ;
- Vattenfall Energies SA est devenue **Alterna Energie France** : les clients sont
  transférés à Alterna, sans changement de contrat ;
- `https://www.vattenfall.fr/` (et toutes ses grilles PDF) **redirige intégralement
  (301) vers `https://www.alterna-energie.fr/`** ; aucune grille tarifaire Vattenfall
  n'est plus publiée.

Constat vérifié le 2026-12-21 : l'ancienne grille
`25_08-B2C-GT-Elec_Verte_Equilibre_1.pdf` renvoie la page d'accueil Alterna (HTML),
donc le scraper basculait sur son repli embarqué à chaque passage — `site_read` restait
faux et **la règle automatique de retrait (MED-165) ne pouvait jamais fermer ses
grilles** (zéro `offer_sightings` en base).

## Ce qui a été fait (migration `f8a9b0c1d2e3`)

- **18 grilles fermées** (« Électricité Verte Équilibre », 9 BASE + 9 HC_HP) avec
  `closure_reason = 'withdrawn'` et `is_active` intact (règle MED-165) ;
- `energy_providers.scraper_urls` vidé (plus rien à rafraîchir) ;
- le fournisseur est retiré de `PriceUpdateService.SCRAPERS` : `has_scraper` est donc
  `false` côté admin et aucun passage quotidien ne le concerne.

Le `downgrade` de la migration ne rouvre que ces 18 grilles (horodatage fixe
`2026-12-21 11:00:00`).

## Historique technique (avant retrait)

Le scraper lisait le PDF officiel de l'offre « Électricité Verte Équilibre » :

| Offre | URL (plus en service) | Type |
|-------|----------------------|------|
| Électricité Verte Équilibre | `https://www.vattenfall.fr/sites/default/files/documents/2025-11/25_08-B2C-GT-Elec_Verte_Equilibre_1.pdf` | PDF |

| Offre | Type | Description |
|-------|------|-------------|
| Électricité Verte Équilibre - Base | `BASE` | Tarif indexé sur TRV |
| Électricité Verte Équilibre - HC | `HC_HP` | Tarif indexé sur TRV, heures creuses |

Puissances : 3, 6, 9, 12, 15, 18, 24, 30, 36 kVA. Source : `pdfminer`, colonne
« Offre Vattenfall TTC ».

## À voir aussi

- Les offres vertes historiques de Vattenfall vivent désormais chez **Alterna**
  (scraper `alterna_scraper.py`, voir [Alterna](./alterna.md)).
- [Retour à l'index des scrapers](./README.md)
