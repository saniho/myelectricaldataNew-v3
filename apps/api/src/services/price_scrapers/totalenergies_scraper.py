"""TotalEnergies price scraper - Fetches tariffs from the 4 current market-offer PDFs.

TotalEnergies ne vend plus que quatre offres aux particuliers, chacune publiée dans
sa propre grille tarifaire PDF (édition 2026) :

- ``Fixe 3 ans Electricité`` (BASE + Heures Pleines/Heures Creuses)
- ``Heures Eco Electricité`` (BASE + HC/HP)
- ``Heures Eco+`` (HC/HP uniquement, option Heures de Vigilance non modélisée)
- ``Charge'Heures`` (HC/HP uniquement, Heures Super Creuses non modélisées)

Les anciennes grilles ``Essentielle`` / ``Verte Fixe`` / ``Online`` ne sont plus
utilisées : elles ne décrivent plus les offres commercialisées.
"""
from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from typing import Any, List

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

STANDARD_POWERS_BASE = [3, 6, 9, 12, 15, 18, 24, 30, 36]
STANDARD_POWERS_HC_HP = [6, 9, 12, 15, 18, 24, 30, 36]


def _parse_number(value: Any) -> float | None:
    """Parse un nombre au format français (``1 234,56``) ; ``None`` si non numérique."""
    if value is None:
        return None
    text = str(value).strip().replace("\n", " ").replace("€", "").replace(" ", "")
    if not re.fullmatch(r"\d+(?:,\d+)?", text):
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _parse_power(value: Any) -> int | None:
    """Extrait la puissance (kVA) d'une cellule ``6 kVA``."""
    if not value:
        return None
    match = re.match(r"^\s*(\d+)\s*kVA\s*$", str(value).replace("\n", " "), re.IGNORECASE)
    return int(match.group(1)) if match else None


_FR_MONTHS = {
    "janv": 1,
    "janvier": 1,
    "fev": 2,
    "fevr": 2,
    "fevrier": 2,
    "février": 2,
    "mars": 3,
    "avr": 4,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juil": 7,
    "juillet": 7,
    "aout": 8,
    "août": 8,
    "sept": 9,
    "septembre": 9,
    "oct": 10,
    "octobre": 10,
    "nov": 11,
    "novembre": 11,
    "dec": 12,
    "déc": 12,
    "decembre": 12,
    "décembre": 12,
}


def _parse_french_date(text: str) -> datetime | None:
    """Extrait la date d'édition du PDF (ex. ``23 nov. 2026``)."""
    match = re.search(
        r"(\d{1,2})\s+"
        r"(janv(?:ier)?|f[ée]vr(?:ier)?|mars|avr(?:il)?|mai|juin|juil(?:let)?|"
        r"ao[ûu]t|sept(?:embre)?|oct(?:obre)?|nov(?:embre)?|d[ée]c(?:embre)?)\.?\s+"
        r"(\d{4})",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    day, month_name, year = match.groups()
    month = _FR_MONTHS.get(month_name.lower())
    if not month:
        return None
    try:
        return datetime(int(year), month, int(day), tzinfo=UTC)
    except ValueError:
        return None


class TotalEnergiesPriceScraper(BasePriceScraper):
    """Scraper for TotalEnergies market offers (4 current tariff grids)."""

    PDF_BASE_URL = (
        "https://www.totalenergies.fr/fileadmin/Digital/Groupe/PDF/Documents_contractuels/"
        "Particuliers/Tarifs_TotalEnergies/fr/"
    )
    FIXE_3ANS_URL = PDF_BASE_URL + "grille-tarifaire-fixe-3ans-particuliers.pdf"
    HEURES_ECO_URL = PDF_BASE_URL + "grille-tarifaire-heures-eco-particuliers.pdf"
    HEURES_ECO_PLUS_URL = PDF_BASE_URL + "grille-tarifaire-heures-eco-plus-particuliers.pdf"
    CHARGE_HEURES_URL = PDF_BASE_URL + "grille-tarifaire-charge-heures-particuliers.pdf"

    DEFAULT_URLS = [
        FIXE_3ANS_URL,
        HEURES_ECO_URL,
        HEURES_ECO_PLUS_URL,
        CHARGE_HEURES_URL,
    ]

    # Relevé TTC des 4 grilles (éditions des 23/11/2026 et 01/12/2026), utilisé
    # uniquement si les PDF ne peuvent pas être téléchargés ou parsés.
    FALLBACK_VALID_FROM = datetime(2026, 12, 1, tzinfo=UTC)
    FALLBACK_PRICES = {
        "Fixe 3 ans Electricité": {
            "BASE": {
                3: (12.13, 0.2327),
                6: (15.86, 0.2327),
                9: (19.88, 0.2309),
                12: (23.76, 0.2309),
                15: (27.40, 0.2309),
                18: (31.14, 0.2309),
                24: (39.14, 0.2309),
                30: (46.47, 0.2309),
                36: (53.88, 0.2309),
            },
            "HC_HP": {
                6: (16.05, 0.2497, 0.1833),
                9: (20.16, 0.2497, 0.1833),
                12: (24.13, 0.2497, 0.1833),
                15: (27.86, 0.2497, 0.1833),
                18: (31.70, 0.2497, 0.1833),
                24: (39.88, 0.2497, 0.1833),
                30: (47.40, 0.2497, 0.1833),
                36: (54.99, 0.2497, 0.1833),
            },
        },
        "Heures Eco Electricité": {
            "BASE": {
                3: (12.13, 0.2001),
                6: (15.86, 0.2001),
                9: (19.88, 0.1985),
                12: (23.76, 0.1985),
                15: (27.40, 0.1985),
                18: (31.41, 0.1985),
                24: (39.49, 0.1985),
                30: (46.92, 0.1985),
                36: (54.41, 0.1985),
            },
            "HC_HP": {
                6: (15.86, 0.2142, 0.1589),
                9: (20.16, 0.2142, 0.1589),
                12: (24.39, 0.2142, 0.1589),
                15: (28.18, 0.2142, 0.1589),
                18: (31.70, 0.2142, 0.1589),
                24: (39.88, 0.2142, 0.1589),
                30: (47.40, 0.2142, 0.1589),
                36: (53.88, 0.2142, 0.1589),
            },
        },
        "Heures Eco+": {
            "BASE": {},
            "HC_HP": {
                6: (15.69, 0.1977, 0.1455),
                9: (19.90, 0.1977, 0.1455),
                12: (24.01, 0.1977, 0.1455),
                15: (27.71, 0.1977, 0.1455),
                18: (31.15, 0.1977, 0.1455),
                24: (39.11, 0.1977, 0.1455),
                30: (46.45, 0.1977, 0.1455),
                36: (52.72, 0.1977, 0.1455),
            },
        },
        "Charge'Heures": {
            "BASE": {},
            "HC_HP": {
                6: (15.69, 0.2302, 0.1576),
                9: (19.90, 0.2302, 0.1576),
                12: (24.01, 0.2302, 0.1576),
                15: (27.71, 0.2302, 0.1576),
                18: (31.15, 0.2302, 0.1576),
                24: (39.11, 0.2302, 0.1576),
                30: (46.45, 0.2302, 0.1576),
                36: (52.72, 0.2302, 0.1576),
            },
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("TotalEnergies")
        self.scraper_urls = scraper_urls or list(self.DEFAULT_URLS)

    async def fetch_offers(self) -> List[OfferData]:
        """Télécharge et parse les grilles PDF ; repli sur les relevés datés en cas d'échec."""
        errors: list[str] = []
        all_offers: List[OfferData] = []

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                for idx, pdf_url in enumerate(self.scraper_urls):
                    try:
                        response = await client.get(pdf_url)
                        if response.status_code != 200:
                            error_msg = (
                                f"Échec du téléchargement du PDF #{idx + 1} "
                                f"(HTTP {response.status_code}) : {pdf_url}"
                            )
                            self.logger.warning(error_msg)
                            errors.append(error_msg)
                            continue

                        offers = await run_sync_in_thread(self._parse_pdf, response.content)
                        if offers:
                            for offer in offers:
                                offer.offer_url = pdf_url
                            all_offers.extend(offers)
                            self.logger.info(
                                f"Parsed {len(offers)} offers from PDF #{idx + 1}: {pdf_url}"
                            )
                        else:
                            error_msg = (
                                f"Échec du parsing du PDF #{idx + 1} - aucune offre extraite : {pdf_url}"
                            )
                            self.logger.warning(error_msg)
                            errors.append(error_msg)
                    except Exception as e:  # pragma: no cover - réseau/parseur
                        error_msg = f"Erreur lors du parsing du PDF #{idx + 1} ({pdf_url}) : {e}"
                        self.logger.warning(error_msg)
                        errors.append(error_msg)
        except Exception as e:  # pragma: no cover - client HTTP
            error_msg = f"Erreur lors du scraping TotalEnergies : {e}"
            self.logger.warning(error_msg)
            errors.append(error_msg)

        if all_offers:
            self.site_read = not errors
            if errors:
                self.logger.warning(
                    "Lecture partielle des grilles TotalEnergies : " + " | ".join(errors)
                )
            return all_offers

        if errors:
            self.logger.info(
                f"Using fallback data for TotalEnergies due to errors: {' | '.join(errors)}"
            )
        fallback_offers = self._get_fallback_offers()
        if fallback_offers:
            self.used_fallback = True
            self.fallback_reason = " | ".join(errors) or "Relevé manuel des grilles"
            return fallback_offers
        raise Exception(
            "Échec complet du scraping TotalEnergies (y compris fallback) : "
            + " | ".join(errors)
        )

    def _parse_pdf(self, pdf_content: bytes) -> List[OfferData]:
        """Parse une grille PDF TotalEnergies en offres structurées."""
        try:
            with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
                pages_text: list[str] = []
                tables: list[list[list[Any]]] = []
                for page in pdf.pages:
                    pages_text.append(page.extract_text() or "")
                    tables.extend(page.extract_tables() or [])

            text = "\n".join(pages_text)
            compact = re.sub(r"\s+", "", text).replace("’", "'").lower()
            valid_from = _parse_french_date(text) or datetime.now(UTC).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )

            if "fixe3ans" in compact:
                return self._parse_fixe_3ans(tables, valid_from)
            if "heureseco+" in compact or "heureseco+" in "".join(
                re.sub(r"\s+", "", str(cell or "")).lower()
                for table in tables
                for row in table[:4]
                for cell in row
            ):
                return self._parse_heures_eco_plus(tables, valid_from)
            if "charge'heures" in compact:
                return self._parse_charge_heures(tables, valid_from)
            if "heureseco" in compact:
                return self._parse_heures_eco(tables, valid_from)

            self.logger.warning("Format de grille TotalEnergies non reconnu")
            return []
        except Exception as e:
            self.logger.warning(f"Erreur de parsing PDF TotalEnergies : {e}")
            return []

    def _parse_fixe_3ans(
        self, tables: list[list[list[Any]]], valid_from: datetime
    ) -> List[OfferData]:
        name = "Fixe 3 ans Electricité"
        base_rows: dict[int, tuple[float, float]] = {}
        hchp_rows: dict[int, tuple[float, float, float]] = {}

        for table in tables:
            header = self._table_header(table)
            if "base" in header and "heures" not in header:
                for row in table:
                    if len(row) < 5:
                        continue
                    power = _parse_power(row[0])
                    if power not in STANDARD_POWERS_BASE:
                        continue
                    sub, kwh = _parse_number(row[2]), _parse_number(row[4])
                    if sub is not None and kwh is not None:
                        base_rows[power] = (sub, kwh)
            elif "heures pleines" in header and "heures creuses" in header:
                for row in table:
                    if len(row) < 7:
                        continue
                    power = _parse_power(row[0])
                    if power not in STANDARD_POWERS_HC_HP:
                        continue
                    sub = _parse_number(row[2])
                    hp = _parse_number(row[4])
                    hc = _parse_number(row[6])
                    if sub is not None and hp is not None and hc is not None:
                        hchp_rows[power] = (sub, hp, hc)

        return self._build_offers(name, base_rows, hchp_rows, valid_from)

    def _parse_heures_eco(
        self, tables: list[list[list[Any]]], valid_from: datetime
    ) -> List[OfferData]:
        name = "Heures Eco Electricité"
        base_rows: dict[int, tuple[float, float]] = {}
        hchp_rows: dict[int, tuple[float, float, float]] = {}

        for table in tables:
            header = self._table_header(table)
            if "heures pleines" not in header or "heures creuses" not in header:
                continue
            if len(table[0]) < 18 if table else True:
                continue
            for row in table:
                if len(row) < 18:
                    continue
                power_base = _parse_power(row[0])
                if power_base in STANDARD_POWERS_BASE:
                    sub = _parse_number(row[2])
                    kwh = _parse_number(row[6])
                    if sub is not None and kwh is not None:
                        base_rows[power_base] = (sub, kwh)
                power_hc = _parse_power(row[7])
                if power_hc in STANDARD_POWERS_HC_HP:
                    sub = _parse_number(row[9])
                    hp = _parse_number(row[13])
                    hc = _parse_number(row[17])
                    if sub is not None and hp is not None and hc is not None:
                        hchp_rows[power_hc] = (sub, hp, hc)

        return self._build_offers(name, base_rows, hchp_rows, valid_from)

    def _parse_heures_eco_plus(
        self, tables: list[list[list[Any]]], valid_from: datetime
    ) -> List[OfferData]:
        name = "Heures Eco+"
        hchp_rows: dict[int, tuple[float, float, float]] = {}
        for table in tables:
            header = self._table_header(table)
            if "heures pleines" not in header or "heures creuses" not in header:
                continue
            if "vigilance" not in header and "heures eco+" not in header:
                continue
            for row in table:
                if len(row) < 9:
                    continue
                power = _parse_power(row[0])
                if power not in STANDARD_POWERS_HC_HP:
                    continue
                sub = _parse_number(row[2])
                hp = _parse_number(row[4])
                hc = _parse_number(row[6])
                if sub is not None and hp is not None and hc is not None:
                    hchp_rows[power] = (sub, hp, hc)
        return self._build_offers(name, {}, hchp_rows, valid_from)

    def _parse_charge_heures(
        self, tables: list[list[list[Any]]], valid_from: datetime
    ) -> List[OfferData]:
        name = "Charge'Heures"
        hchp_rows: dict[int, tuple[float, float, float]] = {}
        for table in tables:
            header = self._table_header(table)
            if "super creuses" not in header and "heures pleines" not in header:
                continue
            for row in table:
                if len(row) < 7:
                    continue
                power = _parse_power(row[0])
                if power not in STANDARD_POWERS_HC_HP:
                    continue
                sub = _parse_number(row[2])
                hp = _parse_number(row[4])
                hc = _parse_number(row[6])
                if sub is not None and hp is not None and hc is not None:
                    hchp_rows[power] = (sub, hp, hc)
        return self._build_offers(name, {}, hchp_rows, valid_from)

    @staticmethod
    def _table_header(table: list[list[Any]]) -> str:
        if not table:
            return ""
        rows = table[:4]
        return " ".join(
            str(cell or "") for row in rows for cell in row
        ).replace("\n", " ").lower()

    def _build_offers(
        self,
        name: str,
        base_rows: dict[int, tuple[float, float]],
        hchp_rows: dict[int, tuple[float, float, float]],
        valid_from: datetime,
    ) -> List[OfferData]:
        offers: List[OfferData] = []
        for power in STANDARD_POWERS_BASE:
            if power not in base_rows:
                continue
            sub, kwh = base_rows[power]
            offers.append(
                OfferData(
                    name=name,
                    offer_type="BASE",
                    description=f"Offre {name} - Option Base - {power} kVA - Prix TTC",
                    subscription_price=sub,
                    base_price=kwh,
                    power_kva=power,
                    valid_from=valid_from,
                )
            )
        for power in STANDARD_POWERS_HC_HP:
            if power not in hchp_rows:
                continue
            sub, hp, hc = hchp_rows[power]
            extra = ""
            if name == "Heures Eco+":
                extra = " (Heures de Vigilance non modélisées)"
            elif name == "Charge'Heures":
                extra = " (Heures Super Creuses non modélisées)"
            offers.append(
                OfferData(
                    name=name,
                    offer_type="HC_HP",
                    description=(
                        f"Offre {name} - Heures Pleines/Heures Creuses - {power} kVA - "
                        f"Prix TTC{extra}"
                    ),
                    subscription_price=sub,
                    hp_price=hp,
                    hc_price=hc,
                    power_kva=power,
                    valid_from=valid_from,
                )
            )
        return offers

    def _get_fallback_offers(self) -> List[OfferData]:
        """Offres issues des relevés TTC datés (repli si aucun PDF n'est exploitable)."""
        offers: List[OfferData] = []
        for name, prices in self.FALLBACK_PRICES.items():
            base_rows = prices["BASE"]
            hchp_rows = prices["HC_HP"]
            offers.extend(
                self._build_offers(name, base_rows, hchp_rows, self.FALLBACK_VALID_FROM)
            )
        return offers

    async def validate_data(self, offers: List[OfferData]) -> bool:
        if not offers:
            return False

        for offer in offers:
            if not offer.name or not offer.offer_type or offer.subscription_price <= 0:
                self.logger.error(f"Invalid offer: {offer.name}")
                return False

            if offer.offer_type == "BASE" and (not offer.base_price or offer.base_price <= 0):
                self.logger.error(f"BASE offer missing base_price: {offer.name}")
                return False

            if offer.offer_type == "HC_HP" and (not offer.hp_price or not offer.hc_price):
                self.logger.error(f"HC_HP offer missing prices: {offer.name}")
                return False

            if offer.power_kva not in STANDARD_POWERS_BASE:
                self.logger.error(f"Invalid power: {offer.power_kva}")
                return False

        return True
