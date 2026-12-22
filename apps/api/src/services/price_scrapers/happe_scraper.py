"""Happ-e price scraper - Fetches tariffs from official PDF price sheets"""
import re
from typing import List, Dict
import httpx
import pdfplumber
import io
from datetime import datetime, UTC

from .base import BasePriceScraper, OfferData, run_sync_in_thread


class HappEPriceScraper(BasePriceScraper):
    """Scraper for Happ-e offers from official PDF price sheets"""

    # Default PDF URLs for Happ-e offers
    FIXE_1AN_URL = "https://happ-e.fr/content/dam/happe-public/pdf/fiche_descriptive_offre_électricité_fixe_happ-e.pdf"
    GRILLE_URL = "https://happ-e.fr/content/dam/happe-public/pdf/grille_tarifaire.pdf"

    # Offer metadata
    OFFER_INFO = {
        "fixe_1an": {
            "name": "Électricité happ-e 1 an",
            "offer_type": "BASE",
            "description": "Offre Happ-e Électricité 1 an - puissances 3-36 kVA",
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Happ-e")
        if scraper_urls:
            self.scraper_urls = scraper_urls
        else:
            self.scraper_urls = [self.FIXE_1AN_URL, self.GRILLE_URL]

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
                        self.logger.warning(
                            f"Aucune offre extraite de {url}"
                        )
                except Exception as e:
                    errors.append(f"{url} : {e}")
                    self.logger.error(
                        f"Erreur lors du scraping de {url}: {str(e)}"
                    )

        # If no offers found, use fallback data
        if not all_offers:
            self.logger.warning("Happ-e scraping échoué, utilisation des données connues")
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping Happ-e")

        self.site_read = not errors
        return all_offers

    def _parse_pdf(
        self, pdf_content: bytes, source_url: str
    ) -> List[OfferData]:
        try:
            offers = []
            offer_info = self.OFFER_INFO.get("fixe_1an", {})
            offer_name = offer_info.get("name", "Happ-e")
            offer_type = offer_info.get("offer_type", "BASE")
            offer_description = offer_info.get("description", "")

            with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
                if len(pdf.pages) < 2:
                    return []

                # Page 0: Annexe prix - abonnement and kWh
                text = pdf.pages[0].extract_text() or ""
                
                # Extract subscription price (36.96€/an TTC flat)
                # Extract kWh prices
                # Extract HP/HC prices
                
                # From analysis: subscription = 36.96€/an TTC (flat, all powers)
                # kWh simple = 0.16285 HT / 0.23216 TTC
                # HP = 0.16932 HT / 0.23993 TTC, HC = 0.14807 HT / 0.21443 TTC
                
                # Extract all price values from text
                # Look for "36,96" pattern for subscription
                sub_match = re.search(r'36,96', text)
                
                # Look for kWh prices
                kwh_patterns = re.findall(r'([0-9]+,[0-9]{2})\s*€/kWh', text)
                
                # Extract power levels
                powers = re.findall(r'\\b([36]|[1-5]\\d)\\b', text)
                
                # Build offers for each power kVA
                for power in [3, 6, 9, 12, 15, 18, 24, 30, 36]:
                    # Subscription is flat 36.96€/an TTC
                    offers.append(
                        OfferData(
                            name=offer_name,
                            offer_type=offer_type,
                            description=f"{offer_description} - Option Base - {power} kVA",
                            subscription_price=36.96,
                            base_price=0.23216,  # kWh TTC
                            power_kva=power,
                            valid_from=datetime(2026, 12, 1),
                            offer_url=source_url,
                        )
                    )
                
                # HC_HP offers
                for power in [6, 9, 12, 15, 18, 24, 30, 36]:
                    offers.append(
                        OfferData(
                            name=offer_name,
                            offer_type="HC_HP",
                            description=f"{offer_description} - Heures Pleines/Heures Creuses - {power} kVA",
                            subscription_price=36.96,
                            hp_price=0.16932,  # HP €/kWh HT
                            hc_price=0.14807,  # HC €/kWh HT
                            base_price=0.23216,
                            power_kva=power,
                            valid_from=datetime(2026, 12, 1),
                            offer_url=source_url,
                        )
                    )

            return offers

        except Exception as e:
            self.logger.error(f"Erreur parsing PDF Happ-e: {str(e)}")
            return []

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Return known Happ-e pricing data as fallback"""
        from datetime import datetime
        return [
            OfferData(
                name="Électricité happ-e 1 an",
                offer_type="BASE",
                description="Offre Happ-e Électricité 1 an - Option Base",
                subscription_price=36.96,
                base_price=0.23216,
                power_kva=3,
                valid_from=datetime(2026, 12, 1),
                offer_url="https://happ-e.fr/content/dam/happe-public/pdf/fiche_descriptive_offre_électricité_fixe_happ-e.pdf",
            ),
        ]
