"""LLUM energie price scraper - Fetches tariffs from official PDF price sheets"""
import re
from typing import List, Dict
import httpx
import pdfplumber
import io
from datetime import datetime, UTC

from .base import BasePriceScraper, OfferData, run_sync_in_thread


class LLUMPriceScraper(BasePriceScraper):
    """Scraper for LLUM energie offers from official PDF price sheets"""

    # Default PDF URLs for LLUM offers
    COMBINE_AOUT_2026_URL = (
        "https://www.llum.fr/hubfs/grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf"
    )
    TRV_AOUT_2024_URL = (
        "https://www.llum.fr/hubfs/06%20-%20Grilles%20tarifaires/Fiches%20informations/LLUM%20-%20Fiche%20Info%20-%20Particuliers%20-%20Ao%C3%BBt%202024%20(TRV).pdf"
    )

    # Offer info
    OFFER_INFO = {
        "combine": {
            "name": "Offre BASE (CU4) - Compteurs LINKY communicants",
            "offer_type": "BASE",
            "description": "LLUM energie - Option Base avec compteurs LINKY",
        },
        "trv": {
            "name": "Offre BASE - Compteurs électroniques et non-communicants",
            "offer_type": "BASE",
            "description": "LLUM energie - Option Base sans compteurs LINKY",
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("LLUM energie")
        if scraper_urls:
            self.scraper_urls = scraper_urls
        else:
            self.scraper_urls = [self.COMBINE_AOUT_2026_URL, self.TRV_AOUT_2024_URL]

    async def fetch_offers(self) -> List[OfferData]:
        all_offers = []
        # Une source introuvable ou illisible empêche de conclure sur l'absence d'une
        # ligne (MED-165) : `site_read` ne devient vrai qu'avec toutes les sources lues.
        errors: List[str] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for url in self.scraper_urls:
                try:
                    response = await client.get(url)
                    if response.status_code != 200:
                        errors.append(f"{url} : HTTP {response.status_code}")
                        self.logger.warning(f"PDF non trouvé: {url}")
                        continue

                    offers = await run_sync_in_thread(
                        self._parse_pdf, response.content, url
                    )

                    if offers:
                        self.logger.info(
                            f"Successfully scraped {len(offers)} offers from {url}"
                        )
                        all_offers.extend(offers)
                    else:
                        errors.append(f"{url} : aucune grille lisible")
                        self.logger.warning(f"Aucune offre extraite de {url}")
                except Exception as e:
                    errors.append(f"{url} : {e}")
                    self.logger.error(f"Erreur lors du scraping de {url}: {str(e)}")

        if not all_offers:
            self.logger.warning("LLUM scraping échoué, utilisation des données connues")
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping LLUM")

        self.site_read = not errors
        return all_offers

    def _parse_pdf(
        self, pdf_content: bytes, source_url: str
    ) -> List[OfferData]:
        try:
            offers = []
            # Determine offer type from URL
            offer_key = "combine" if "AOUT_2026" in source_url else "trv"
            offer_info = self.OFFER_INFO.get(offer_key, {})
            offer_name = offer_info.get("name", "LLUM energie")
            offer_type = offer_info.get("offer_type", "BASE")
            offer_description = offer_info.get("description", "")

            with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
                if len(pdf.pages) < 1:
                    return []

                text = pdf.pages[0].extract_text() or ""

                # Extract pricing data from the PDF
                # LLUM PDF structure: power kVA, abonnement HT, abonnement TTC, kWh HT, kWh TTC
                # Pattern: "3 9,22 12,13" then "0,19 0,19" for kWh base price

                # Extract all "power HT TTC" lines
                power_lines = re.findall(
                    r"^\s*(\d+)\s+([0-9][0-9,]?[0-9])\s+([0-9][0-9,]?[0-9])",
                    text,
                    re.MULTILINE,
                )

                # Extract kWh unit prices
                kwh_lines = re.findall(
                    r"\*\*Dont prix de l\x27électron HTT :\s*([0-9][0-9,.]*)\s*€",
                    text,
                )

                # Build BASE offers for each power kVA
                for line in power_lines:
                    power = int(line[0])
                    if power not in [3, 6, 9, 12, 15, 18, 24, 30, 36]:
                        continue
                    ht = float(line[1].replace(",", "."))
                    ttc = float(line[2].replace(",", "."))
                    
                    # Determine kWh price
                    kwh_ht = kwh_ttc = None
                    if kwh_lines:
                        # First kWh line is usually HT, second might be TTC
                        kwh_ht = float(kwh_lines[0].replace(",", "."))
                        if len(kwh_lines) > 1:
                            kwh_ttc = float(kwh_lines[1].replace(",", "."))

                    offers.append(
                        OfferData(
                            name=offer_name,
                            offer_type=offer_type,
                            description=f"{offer_description} - {power} kVA",
                            subscription_price=ttc,
                            base_price=kwh_ttc,
                            hp_price=kwh_ht,
                            power_kva=power,
                            valid_from=datetime(2026, 12, 1),
                            offer_url=source_url,
                        )
                    )

                # Also create an offer without specific power (min/max will be handled)
                # But we need per-power offers, so we've already extracted them

            return offers

        except Exception as e:
            self.logger.error(f"Erreur parsing PDF LLUM: {str(e)}")
            return []

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Return known LLUM pricing data as fallback"""
        from datetime import datetime
        return [
            OfferData(
                name="Offre BASE (CU4) - Compteurs LINKY communicants",
                offer_type="BASE",
                description="LLUM energie - Option Base avec compteurs LINKY",
                subscription_price=39.71,  # 36 kVA TTC
                base_price=0.13565,  # kWh TTC for 3 kVA
                power_kva=3,
                valid_from=datetime(2026, 7, 31),
                offer_url="https://www.llum.fr/hubfs/grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf",
            ),
        ]
