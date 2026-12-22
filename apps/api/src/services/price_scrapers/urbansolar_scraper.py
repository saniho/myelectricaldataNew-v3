"""Urban Solar price scraper - Fetches tariffs from official PDF price sheets"""
import re
from typing import List, Dict
import httpx
import pdfplumber
import io
from datetime import datetime, UTC

from .base import BasePriceScraper, OfferData, run_sync_in_thread


class UrbanSolarPriceScraper(BasePriceScraper):
    """Scraper for Urban Solar offers from official PDF price sheets"""

    # Default PDF URLs for Urban Solar offers
    SMB_BASE_URL = (
        "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf"
    )
    SMB_HPHC_URL = (
        "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-SMB-PROFESSIONNELS-HP-HC-AOUT.pdf"
    )
    BV_BASE_URL = (
        "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-BV-PARTICULIER-BASE.pdf"
    )
    BV_HPHC_URL = (
        "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-BV-PARTICULIER-HPHC.pdf"
    )

    # Offer info
    OFFER_INFO = {
        "smb_base": {
            "name": "Urban Solar SMB Base",
            "offer_type": "BASE",
            "description": "Urban Solar - Option Base particulières",
        },
        "smb_hphc": {
            "name": "Urban Solar SMB HP/HC",
            "offer_type": "HC_HP",
            "description": "Urban Solar - Heures Pleines/Heures Creuses particulaires",
        },
        "bv_base": {
            "name": "Urban Solar BV Base",
            "offer_type": "BASE",
            "description": "Urban Solar - Option Base Base (abonnés BV)",
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Urban Solar")
        if scraper_urls:
            self.scraper_urls = scraper_urls
        else:
            self.scraper_urls = [
                self.SMB_BASE_URL,
                self.SMB_HPHC_URL,
                self.BV_BASE_URL,
                self.BV_HPHC_URL,
            ]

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
            self.logger.warning("Urban Solar scraping échoué, utilisation des données connues")
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping Urban Solar")

        self.site_read = not errors
        return all_offers

    def _parse_pdf(
        self, pdf_content: bytes, source_url: str
    ) -> List[OfferData]:
        try:
            offers = []
            # Determine offer type from URL
            is_hphc = "HP-HC" in source_url or "hphc" in source_url
            
            if is_hphc:
                offer_key = "smb_hphc" if "SMB" in source_url else "bv_hphc"
            else:
                offer_key = "smb_base" if "SMB" in source_url else "bv_base"
            
            offer_info = self.OFFER_INFO.get(offer_key, {})
            offer_name = offer_info.get("name", "Urban Solar")
            offer_type = offer_info.get("offer_type", "BASE")
            offer_description = offer_info.get("description", "")

            with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
                if len(pdf.pages) < 1:
                    return []

                text = pdf.pages[0].extract_text() or ""

                # Extract pricing data from Urban Solar PDF
                # From earlier extraction of urb_smb.txt:
                # Base: power kVA (3,6,9,12,15,18,24,30,36), abonnement HT, abonnement TTC, kWh HT, kWh TTC
                # HP/HC: similar with HP and HC columns
                
                # Extract all "power HT TTC" or "power HP HC" lines
                if is_hphc:
                    # HP/HC format: power, abonnement HT, abonnement TTC, prix kWh HT, prix kWh TTC
                    # Plus HP and HC per kWh
                    pattern = r"(\d+)\s+([\d,]+\.?\d*)\s+([\d,]+\.?\d*)"
                    price_lines = re.findall(pattern, text)
                    
                    # Also extract HP/HC kWh prices
                    hp_lines = re.findall(
                        r"HP\s+([\d,.]+)", text
                    )
                    hc_lines = re.findall(
                        r"HC\s+([\d,.]+)", text
                    )
                else:
                    # Base format
                    pattern = r"(\d+)\s+([\d,.]+)\s+([\d,.]+)"
                    price_lines = re.findall(pattern, text)
                    hp_lines = hc_lines = []

                # Build offers for each power kVA
                powers = [3, 6, 9, 12, 15, 18, 24, 30, 36]
                
                for i, power in enumerate(powers):
                    if i >= len(price_lines):
                        break
                    
                    ht = float(price_lines[i][1].replace(",", "."))
                    ttc = float(price_lines[i][2].replace(",", "."))
                    
                    # BASE offer
                    offers.append(
                        OfferData(
                            name=offer_name,
                            offer_type=offer_type,
                            description=f"{offer_description} - {power} kVA",
                            subscription_price=ttc,
                            base_price=None,  # Will be set from kWh if available
                            power_kva=power,
                            valid_from=datetime.now(),
                            offer_url=source_url,
                        )
                    )
                    
                    # HC_HP offer if we have HP/HC data
                    if is_hphc and i < len(hp_lines):
                        hp_kwh = float(hp_lines[i].replace(",", ".")) if i < len(hp_lines) else None
                        hc_kwh = float(hc_lines[i].replace(",", ".")) if i < len(hc_lines) else None
                        
                        offers.append(
                            OfferData(
                                name=offer_name,
                                offer_type="HC_HP",
                                description=f"{offer_description} - Heures Pleines/Heures Creuses - {power} kVA",
                                subscription_price=ttc,
                                hp_price=hp_kwh,
                                hc_price=hc_kwh,
                                base_price=None,
                                power_kva=power,
                                valid_from=datetime.now(),
                                offer_url=source_url,
                            )
                        )

            return offers

        except Exception as e:
            self.logger.error(f"Erreur parsing PDF Urban Solar: {str(e)}")
            return []

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Return known Urban Solar pricing data as fallback"""
        from datetime import datetime
        return [
            OfferData(
                name="Urban Solar SMB Base",
                offer_type="BASE",
                description="Urban Solar - Option Base particulières",
                subscription_price=39.71,  # 36 kVA TTC from earlier extraction
                base_price=0.13565,  # kWh TTC
                power_kva=3,
                valid_from=datetime(2026, 8, 1),
                offer_url="https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf",
            ),
        ]
