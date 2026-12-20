"""Alpiq price scraper - Fetches tariffs from the current \"Électricité Sérénité\" PDF.

Alpiq ne commercialise plus qu'une offre aux particuliers : **Électricité Sérénité**,
indexée sur le TRV avec une remise de 0,5 % sur le prix du kWh HT. Les anciennes
offres ``Électricité Stable -21,5%`` / ``-8%`` et ``Électricité Référence -4%``
ne sont plus produites.
"""
from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from typing import Any, List

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

OFFER_NAME = "Électricité Sérénité"
STANDARD_POWERS_BASE = [3, 6, 9, 12, 15, 18, 24, 30, 36]
STANDARD_POWERS_HC_HP = [6, 9, 12, 15, 18, 24, 30, 36]


def _parse_number(value: Any) -> float | None:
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
    if not value:
        return None
    match = re.match(r"^\s*(\d+)\s*kVA\s*$", str(value).replace("\n", " "), re.IGNORECASE)
    return int(match.group(1)) if match else None


class AlpiqScraper(BasePriceScraper):
    """Scraper de l'offre unique Alpiq « Électricité Sérénité »."""

    TARIFF_PDF_URL = (
        "https://particuliers.alpiq.fr/grille-tarifaire/particuliers/gtr_elec_part.pdf"
    )

    # Grille « Valable à compter du 01/11/2026 ».
    VALID_FROM = datetime(2026, 11, 1, tzinfo=UTC)

    # Abonnements TTC (€/mois), identiques au tarif réglementé.
    SUBSCRIPTIONS = {
        3: 12.13,
        6: 15.86,
        9: 19.88,
        12: 23.76,
        15: 27.40,
        18: 31.14,
        24: 39.14,
        30: 46.47,
        36: 53.88,
    }

    # Relevé TTC exact de la grille (repli si le PDF est inaccessible).
    FALLBACK_BASE_PRICES = {
        3: 0.199248,
        6: 0.199248,
        9: 0.197695,
        12: 0.197695,
        15: 0.197695,
        18: 0.197695,
        24: 0.197695,
        30: 0.197695,
        36: 0.197695,
    }
    FALLBACK_HP_PRICE = 0.213337
    FALLBACK_HC_PRICE = 0.158293

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("AlpIQ")
        self.scraper_urls = scraper_urls or [self.TARIFF_PDF_URL]

    def _candidate_urls(self) -> list[str]:
        urls: list[str] = []
        for url in [*self.scraper_urls, self.TARIFF_PDF_URL]:
            if url and url not in urls:
                urls.append(url)
        return urls

    async def fetch_offers(self) -> List[OfferData]:
        """Télécharge la grille en vigueur et extrait Électricité Sérénité."""
        errors: list[str] = []
        offers: List[OfferData] = []
        used_url: str | None = None

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for url in self._candidate_urls():
                try:
                    if not url.lower().endswith(".pdf"):
                        continue
                    response = await client.get(url)
                    if response.status_code != 200:
                        error_msg = (
                            f"Échec du téléchargement du PDF Alpiq "
                            f"(HTTP {response.status_code}) : {url}"
                        )
                        self.logger.warning(error_msg)
                        errors.append(error_msg)
                        continue

                    parsed = await run_sync_in_thread(self._parse_pdf, response.content)
                    if parsed:
                        offers = parsed
                        used_url = url
                        break

                    error_msg = f"PDF Alpiq sans offre Électricité Sérénité exploitable : {url}"
                    self.logger.warning(error_msg)
                    errors.append(error_msg)
                except Exception as e:  # pragma: no cover - réseau
                    error_msg = f"Erreur lors du scraping {url}: {e}"
                    self.logger.warning(error_msg)
                    errors.append(error_msg)

        if offers and used_url:
            for offer in offers:
                offer.offer_url = used_url
            self.site_read = not errors
            self.logger.info(
                f"Successfully scraped {len(offers)} Alpiq offers from PDF: {used_url}"
            )
            return offers

        self.logger.info(
            f"Using fallback data for AlpIQ due to errors: {' | '.join(errors)}"
        )
        fallback_offers = self._get_fallback_offers()
        if fallback_offers:
            self.used_fallback = True
            self.fallback_reason = " | ".join(errors) or "Relevé manuel de la grille"
            return fallback_offers
        raise Exception(
            f"Échec complet du scraping AlpIQ (y compris fallback) : {' | '.join(errors)}"
        )

    def _parse_pdf(self, pdf_content: bytes) -> List[OfferData]:
        try:
            with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
                texts: list[str] = []
                tables: list[list[list[Any]]] = []
                for page in pdf.pages:
                    texts.append(page.extract_text() or "")
                    tables.extend(page.extract_tables() or [])

            text = "\n".join(texts)
            compact = re.sub(r"\s+", "", text).lower()
            if "serenite" not in compact and "sérénité" not in text.lower():
                return []

            valid_from = self._extract_validity_date(text) or self.VALID_FROM
            return self._parse_tables(tables, valid_from)
        except Exception as e:
            self.logger.error(f"Error parsing Alpiq PDF: {e}", exc_info=True)
            return []

    def _parse_tables(
        self, tables: list[list[list[Any]]], valid_from: datetime
    ) -> List[OfferData]:
        """Extrait abonnements et prix TTC Alpiq de la grille (tableaux pdfplumber)."""
        tariff_table = None
        for table in tables:
            if not table or len(table) < 8 or len(table[0]) < 18:
                continue
            flat = " ".join(
                str(cell or "") for row in table[:6] for cell in row
            ).lower()
            if "puissance" in flat and "kwh" in flat and "alpiq" in flat:
                tariff_table = table
                break
        if not tariff_table:
            return []

        base_sub: dict[int, float] = {}
        hchp_sub: dict[int, float] = {}
        base_price_by_power: dict[int, float] = {}
        hp_by_power: dict[int, float] = {}
        hc_by_power: dict[int, float] = {}

        current_base: float | None = None
        current_hp: float | None = None
        current_hc: float | None = None

        for row in tariff_table:
            if len(row) < 18:
                # Certaines lignes fusionnées n'ont pas 18 cellules : on les ignore.
                continue
            left_power = _parse_power(row[0])
            right_power = _parse_power(row[7])
            sub_left = _parse_number(row[2])
            sub_right = _parse_number(row[9])

            if left_power in STANDARD_POWERS_BASE and sub_left is not None:
                base_sub[left_power] = sub_left
            if right_power in STANDARD_POWERS_HC_HP:
                if sub_right is not None:
                    hchp_sub[right_power] = sub_right
                elif sub_left is not None:
                    hchp_sub[right_power] = sub_left
            if left_power is None and right_power in STANDARD_POWERS_BASE and sub_left is not None:
                base_sub[right_power] = sub_left

            base_price = _parse_number(row[6])
            if base_price is not None:
                current_base = base_price
            power_for_base = left_power or right_power
            if (
                power_for_base in STANDARD_POWERS_BASE
                and current_base is not None
            ):
                base_price_by_power[power_for_base] = current_base

            hp_price = _parse_number(row[13])
            if hp_price is not None:
                current_hp = hp_price
            hc_price = _parse_number(row[17])
            if hc_price is not None:
                current_hc = hc_price
            if right_power in STANDARD_POWERS_HC_HP:
                if current_hp is not None:
                    hp_by_power[right_power] = current_hp
                if current_hc is not None:
                    hc_by_power[right_power] = current_hc

        offers: List[OfferData] = []
        for power in STANDARD_POWERS_BASE:
            if power not in base_price_by_power or power not in base_sub:
                continue
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="BASE",
                    description=(
                        f"{OFFER_NAME} - Option Base - {power} kVA - "
                        "indexée sur le TRV, remise de 0,5 % sur le kWh HT - Prix TTC"
                    ),
                    subscription_price=base_sub[power],
                    base_price=base_price_by_power[power],
                    power_kva=power,
                    valid_from=valid_from,
                )
            )
        for power in STANDARD_POWERS_HC_HP:
            if (
                power not in hp_by_power
                or power not in hc_by_power
                or power not in hchp_sub
            ):
                continue
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="HC_HP",
                    description=(
                        f"{OFFER_NAME} - Heures Pleines/Heures Creuses - {power} kVA - "
                        "indexée sur le TRV, remise de 0,5 % sur le kWh HT - Prix TTC"
                    ),
                    subscription_price=hchp_sub[power],
                    hp_price=hp_by_power[power],
                    hc_price=hc_by_power[power],
                    power_kva=power,
                    valid_from=valid_from,
                )
            )
        return offers

    def _extract_validity_date(self, text: str) -> datetime | None:
        """Extrait la date de validité (``Valable à compter du 01/11/2026`` ou en lettres)."""
        numeric = re.search(
            r"Valable\s+(?:à\s+)?compter\s+du\s+(\d{1,2})/(\d{1,2})/(\d{4})",
            text,
            re.IGNORECASE,
        )
        if numeric:
            day, month, year = numeric.groups()
            try:
                return datetime(int(year), int(month), int(day), tzinfo=UTC)
            except ValueError:
                return None

        date_match = re.search(
            r"Valable\s+(?:à\s+)?compter\s+du\s+(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})",
            text,
            re.IGNORECASE,
        )
        months_fr = {
            "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4,
            "mai": 5, "juin": 6, "juillet": 7, "août": 8, "aout": 8,
            "septembre": 9, "octobre": 10, "novembre": 11,
            "décembre": 12, "decembre": 12,
        }
        if date_match:
            day, month_str, year = date_match.groups()
            month = months_fr.get(month_str.lower(), 1)
            return datetime(int(year), month, int(day), tzinfo=UTC)
        return None

    def _get_fallback_offers(self) -> List[OfferData]:
        offers: List[OfferData] = []
        for power in STANDARD_POWERS_BASE:
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="BASE",
                    description=(
                        f"{OFFER_NAME} - Option Base - {power} kVA - "
                        "indexée sur le TRV, remise de 0,5 % sur le kWh HT - Prix TTC"
                    ),
                    subscription_price=self.SUBSCRIPTIONS[power],
                    base_price=self.FALLBACK_BASE_PRICES[power],
                    power_kva=power,
                    valid_from=self.VALID_FROM,
                )
            )
        for power in STANDARD_POWERS_HC_HP:
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="HC_HP",
                    description=(
                        f"{OFFER_NAME} - Heures Pleines/Heures Creuses - {power} kVA - "
                        "indexée sur le TRV, remise de 0,5 % sur le kWh HT - Prix TTC"
                    ),
                    subscription_price=self.SUBSCRIPTIONS[power],
                    hp_price=self.FALLBACK_HP_PRICE,
                    hc_price=self.FALLBACK_HC_PRICE,
                    power_kva=power,
                    valid_from=self.VALID_FROM,
                )
            )
        return offers

    async def validate_data(self, offers: List[OfferData]) -> bool:
        if not offers:
            return False

        valid_powers = STANDARD_POWERS_BASE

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

            if offer.power_kva not in valid_powers:
                self.logger.error(f"Invalid power: {offer.power_kva}")
                return False

        return True
