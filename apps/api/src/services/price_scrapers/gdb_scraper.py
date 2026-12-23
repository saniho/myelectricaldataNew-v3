"""Gaz de Bordeaux / Ecodigo price scraper - Fetches tariffs from official API"""
from typing import List
import httpx
from datetime import datetime, UTC

from .base import BasePriceScraper, OfferData


class GazDeBordeauxPriceScraper(BasePriceScraper):
    """Scraper for Gaz de Bordeaux / Ecodigo offers from official API"""

    # API base URL
    BASE_URL = "https://souscription.gazdebordeaux.fr"

    # Offer categories and their tariff codes
    OFFER_INFO = {
        "NOVAFIXEE3": {
            "name": "NovaFixe Elec",
            "offer_type": "BASE",
            "description": "Gaz de Bordeaux - Offre fixe 3 ans",
            "tar_code": "EVFIX_3D6",
        },
        "NOVAFLEXE2": {
            "name": "NovaFlex Elec",
            "offer_type": "BASE",
            "description": "Gaz de Bordeaux - Offre indexée 2 ans",
            "tar_code": "EVFLX_2D6",
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Gaz de Bordeaux")
        self.scraper_urls = scraper_urls or []

    async def fetch_offers(self) -> List[OfferData]:
        all_offers = []
        # Une source inaccessible empêche de conclure sur l'absence d'une ligne
        # (MED-165) : `site_read` ne devient vrai qu'avec toutes les sources lues.
        errors: List[str] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Query the API for each offer type
            for key, info in self.OFFER_INFO.items():
                tar_code = info["tar_code"]
                try:
                    response = await client.get(
                        f"{self.BASE_URL}/api/prices/elec/{tar_code}/33000"
                    )
                    if response.status_code != 200:
                        errors.append(f"{key} : HTTP {response.status_code}")
                        self.logger.warning(
                            f"API returned {response.status_code} for {key}"
                        )
                        continue

                    data = response.json()
                    prices_data = data.get("prices", [])
                    if not prices_data:
                        errors.append(f"{key} : tarifs vides")
                        continue

                    for price_entry in prices_data:
                        # Chaque prix expose la liste valeurParPuissanceType :
                        # {puissance: N, valeurParOptionTarifaireType: {...}}
                        for pv in price_entry.get("valeurParPuissanceType", []):
                            puissance = pv.get("puissance")
                            vp = pv.get("valeurParOptionTarifaireType", {})

                            if puissance is None:
                                continue

                            # Extract BASE subscription and kWh.
                            # Les puissances ≥ 18 kVA sont publiées sans abonnement BASE
                            # (option BASE non proposée) : on saute seulement ce bloc,
                            # l'offre HC/HP reste à lire pour ces puissances.
                            abonnement_base = vp.get("abonnementBase")
                            consommation_base = vp.get("consommationBase")

                            if abonnement_base is not None:
                                all_offers.append(
                                    OfferData(
                                        name=info["name"],
                                        offer_type=info["offer_type"],
                                        description=f"{info['description']} - puissance {puissance} kVA",
                                        subscription_price=float(abonnement_base),
                                        base_price=float(consommation_base) if consommation_base else None,
                                        power_kva=puissance,
                                        valid_from=datetime.now(UTC),
                                        offer_url=f"{self.BASE_URL}/api/offers/elec/{tar_code}",
                                    )
                                )

                            # Extract HC/HP if available
                            hp_hc = vp.get("abonnementHPHC")
                            if hp_hc is not None:
                                # Also need consumption HP/HC
                                all_offers.append(
                                    OfferData(
                                        name=info["name"],
                                        offer_type="HC_HP",
                                        description=f"{info['description']} - Heures Pleines/Heures Creuses - puissance {puissance} kVA",
                                        subscription_price=float(hp_hc),
                                        hp_price=float(vp.get("consommationHP", 0)),
                                        hc_price=float(vp.get("consommationHC", 0)),
                                        base_price=float(consommation_base) if consommation_base else None,
                                        power_kva=puissance,
                                        valid_from=datetime.now(UTC),
                                        offer_url=f"{self.BASE_URL}/api/offers/elec/{tar_code}",
                                    )
                                )

                    self.logger.info(
                        f"Successfully scraped offer {info['name']} ({len(prices_data)} tariffs)"
                    )

                except Exception as e:
                    errors.append(f"{key} : {e}")
                    self.logger.error(
                        f"Erreur lors du scraping de {key}: {str(e)}"
                    )

        if not all_offers:
            self.logger.warning("Gaz de Bordeaux scraping échoué")
            # Return empty rather than fallback - let the service handle it
            return []

        self.site_read = not errors
        return all_offers

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Return known Gaz de Bordeaux pricing data as fallback"""
        from datetime import datetime
        return [
            OfferData(
                name="NovaFixe Elec",
                offer_type="BASE",
                description="Gaz de Bordeaux - Offre fixe 3 ans - puissance 3 kVA",
                subscription_price=12.13,
                base_price=0.18233,
                power_kva=3,
                valid_from=datetime(2025, 1, 31),
                offer_url="https://cdn-wp.ecodigo.fr/uploads/2026/06/Grille-tarifaire-Elec-GAZ-DE-BORDEAUX-202606.pdf",
            ),
        ]
