"""LLUM energie : la grille tarifaire officielle « particuliers – à compter du 1er décembre 2026 ».

Source : `https://www.llum.fr/hubfs/grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf`
(HTTP 200, une seule page, deux sections).

La grille publie, pour chaque puissance et chaque section, un **abonnement mensuel TTC** et des
prix du kWh saisonniers :

- Saison haute (hiver, 01/11 → 31/03) : HPH / HCH
- Saison basse (été, 01/04 → 31/10) : HPB / HCB

Les prix sont « tout compris » : l'abonnement inclut la CTA (part fixe d'acheminement) et le
kWh inclut la CSPE (voir le bloc « Taxes » du PDF : « Les prix incluent la fourniture et
l'acheminement de l'énergie électrique »). La base publie donc l'abonnement tel quel en
€/mois TTC et l'énergie en €/kWh TTC, sans addition.

Deux offres sont produites, identifiées par le titre de leur section (jamais par l'URL) :

| Section | offer_type | Puissances | Prix saisonniers |
|---------|-----------|------------|------------------|
| Offre BASE (CU4) - Compteurs LINKY communicants | `SEASONAL` | 3 → 36 kVA (9) | hiver HPH/HCH, été HPB/HCB |
| Offre HEURES PLEINES / HEURES CREUSES (MU4) - Compteurs LINKY communicants | `SEASONAL` | 6 → 36 kVA (8) | hiver HPH/HCH, été HPB/HCB |

Le 3 kVA n'est pas publié en MU4 (pas de colonne HP/HC).

Une ligne illisible, une puissance manquante ou une date de grille absente lève
``ValueError`` → la source est comptée en erreur et ``site_read`` reste faux (MED-165).
Le repli sur les données connues ne prouve rien du site et ne ferme aucune ligne.
"""
import io
import re
from datetime import UTC, datetime
from typing import Dict, List

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

# URL utile : l'autre URL de `scraper_urls` (fiche TRV août 2024) ne porte pas de grille.
COMBINE_URL = (
    "https://www.llum.fr/hubfs/"
    "grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf"
)

# Sous-chaînes distinctives des titres de section (le PDF perd parfois les accents).
# Chaque entrée : (sous-titre de recherche, nom de l'offre, puissances attendues).
_SECTION_TITLES = [
    ("offre base (cu4)", "Offre BASE (CU4) - Compteurs LINKY communicants",
     (3, 6, 9, 12, 15, 18, 24, 30, 36)),
    ("offre heures pleines", "Offre HEURES PLEINES / HEURES CREUSES (MU4) - Compteurs LINKY communicants",
     (6, 9, 12, 15, 18, 24, 30, 36)),
]

# Ligne d'abonnement : « 3 9,22 12,13 » (puissance HT TTC).
_ABO = re.compile(r"^(\d{1,2})\s+(\d+,\d{2})\s+(\d+,\d{2})", re.M)
# 8 prix à 5 décimales : HPH_HT HPH_TTC HCH_HT HCH_TTC HPB_HT HPB_TTC HCB_HT HCB_TTC.
# Les valeurs TTC sont aux indices impaires (1, 3, 5, 7). On prend les 8 premiers de la
# section (le texte peut contenir d'autres nombres à 5 décimales après, ex. taxe TICFE).
_DEC5 = re.compile(r"\b\d+,\d{5}\b")
# Date de vigueur : « à compter du 1er décembre 2026 ».
_DATE = re.compile(r"(\d{1,2})er?\s+([a-zà-ÿ]+)\s+(\d{4})", re.I)

_MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def _strip(text: str) -> str:
    """Retire les accents (ex: 'décembre' → 'decembre')."""
    import unicodedata

    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    ).lower()


def _nb(texte: str) -> float:
    return float(texte.replace(",", "."))


def _lignes_abo(texte: str) -> Dict[int, float]:
    """puissance → abonnement mensuel TTC."""
    return {
        int(puissance): _nb(ttc)
        for puissance, _ht, ttc in _ABO.findall(texte)
    }


def _prix_kwh(texte: str) -> tuple[float, float, float, float]:
    """HPH_TTC, HCH_TTC, HPB_TTC, HCB_TTC (valeurs TTC = impaires parmi les 8 premiers)."""
    prix = [_nb(v) for v in _DEC5.findall(texte)][:8]
    if len(prix) < 8:
        raise ValueError(f"{len(prix)} prix kWh au lieu de 8")
    return prix[1], prix[3], prix[5], prix[7]


def _date_vigueur(texte: str) -> datetime:
    match = _DATE.search(texte)
    if not match:
        raise ValueError("date de vigueur illisible")
    jour, mois, annee = (
        int(match.group(1)),
        _MONTHS[_strip(match.group(2))],
        int(match.group(3)),
    )
    return datetime(annee, mois, jour, tzinfo=UTC)


class LLUMPriceScraper(BasePriceScraper):
    """Grille officielle LLUM, parsée par section (pdfplumber, pas d'OCR)."""

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("LLUM energie")
        self.scraper_urls = scraper_urls or [COMBINE_URL]
        # Sources non lues : `site_read` en découle (MED-165).
        self.errors: List[str] = []

    async def fetch_offers(self) -> List[OfferData]:
        errors: List[str] = []
        par_cle: Dict[tuple, OfferData] = {}

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for url in self.scraper_urls:
                try:
                    response = await client.get(url)
                    if response.status_code != 200:
                        errors.append(f"{url} : HTTP {response.status_code}")
                        self.logger.warning(f"PDF non trouvé: {url}")
                        continue

                    offers = await run_sync_in_thread(self._parse_pdf, response.content, url)

                    if not offers:
                        errors.append(f"{url} : aucune grille lisible")
                        self.logger.warning(f"Aucune offre extraite de {url}")
                        continue

                    self.logger.info(f"Successfully scraped {len(offers)} offers from {url}")
                    for offer in offers:
                        par_cle.setdefault(
                            (offer.name, offer.offer_type, offer.power_kva), offer
                        )
                except Exception as e:
                    errors.append(f"{url} : {e}")
                    self.logger.error(f"Erreur lors du scraping de {url}: {str(e)}")

        all_offers = list(par_cle.values())
        self.errors = errors

        if not all_offers:
            self.logger.warning("LLUM scraping échoué, utilisation des données connues")
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping LLUM")

        self.site_read = not errors
        return all_offers

    def _parse_pdf(self, pdf_content: bytes, source_url: str) -> List[OfferData]:
        """Extrait les deux sections SEASONAL du PDF combine LLUM.

        Raises:
            ValueError: section, puissance ou prix manquant — source en erreur.
        """
        with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
            page = "\n".join(pg.extract_text() or "" for pg in pdf.pages)

        valid_from = _date_vigueur(page)
        bas = page.lower()
        offres: List[OfferData] = []

        for titre_lower, nom, puissances in _SECTION_TITLES:
            debut = bas.find(titre_lower)
            if debut < 0:
                raise ValueError(f"section {titre_lower} introuvable")
            suite = page[debut:]
            # Fin de section : début de la section suivante ou fin de page.
            suivantes = [
                bas.find(t2, debut + 1) for t2, _, _ in _SECTION_TITLES if t2 != titre_lower
            ]
            suivantes = [s for s in suivantes if s >= 0]
            fin = min(suivantes) if suivantes else len(suite)
            suite = suite[:fin]

            abonnements = _lignes_abo(suite)
            manquantes = [p for p in puissances if p not in abonnements]
            if manquantes:
                raise ValueError(f"{nom} : puissances illisibles {manquantes}")

            hp_w, hc_w, hp_s, hc_s = _prix_kwh(suite)

            for puissance in puissances:
                offres.append(
                    OfferData(
                        name=nom,
                        offer_type="SEASONAL",
                        description=f"LLUM energie - {nom} - {puissance} kVA",
                        subscription_price=abonnements[puissance],
                        hp_price_winter=hp_w,
                        hc_price_winter=hc_w,
                        hp_price_summer=hp_s,
                        hc_price_summer=hc_s,
                        power_kva=puissance,
                        valid_from=valid_from,
                        offer_url=source_url,
                    )
                )

        return offres

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Repli : grille connue au 01/12/2026 (3 kVA, BASE)."""
        return [
            OfferData(
                name="Offre BASE (CU4) - Compteurs LINKY communicants",
                offer_type="SEASONAL",
                description="LLUM energie - Offre BASE (CU4) - Compteurs LINKY communicants - 3 kVA",
                subscription_price=12.13,
                hp_price_winter=0.27776,
                hc_price_winter=0.23420,
                hp_price_summer=0.20564,
                hc_price_summer=0.19953,
                power_kva=3,
                valid_from=datetime(2026, 12, 1, tzinfo=UTC),
                offer_url=COMBINE_URL,
            )
        ]
