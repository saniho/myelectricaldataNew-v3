"""Priméo Énergie price scraper - Fetches tariffs from Priméo Énergie"""

from datetime import UTC, datetime
from typing import List

import httpx

from .base import BasePriceScraper, OfferData


class PrimeoEnergiePriceScraper(BasePriceScraper):
    """Scraper de l'offre unique de Priméo Énergie.

    Le site ne vend plus qu'une grille, « Offre Fixe Sereine » (applicable depuis
    le 04/11/2026, prix bloqués jusqu'au 31/07/2029). Sa grille tarifaire publie le
    tableau des prix sous forme d'image : aucun prix n'est extractible en texte.
    Les prix viennent donc de `FALLBACK_PRICES`, relevé manuel daté du 2026-12-15,
    qui EST la source de vérité (et non un simple repli). Le téléchargement du PDF
    reste utile : il vérifie que la grille est toujours en ligne et renseigne
    `offer_url`.

    Historique : l'ancienne grille « Fixe -20% » avait une URL retirée du site
    (HTTP 404) et son parseur embarquait des valeurs de prix codées en dur : chaque
    rafraîchissement « réussissait » ainsi avec les prix de 2025 et régénérait
    17 lignes fantômes d'un nom retiré de la commercialisation (fermées par la
    migration ``20261215_1000_d4e5f6a7b8c9_close_primeo_phantom``). Aucun prix
    n'est plus caché dans un parseur : `FALLBACK_PRICES` est daté, documenté et
    vérifié par les tests.
    """

    # Grille tarifaire en vigueur (lien « Conditions générales de vente » du site)
    TARIFF_PDF_URL = (
        "https://particuliers.primeo-energie.fr/wp-content/uploads/GT-FD_Offre-Fixe-Sereine.pdf"
    )

    OFFER_NAME = "Offre Fixe Sereine"

    # L'offre est applicable depuis le 04/11/2026 (00:00 Europe/Paris =
    # 2026-11-03 23:00 UTC) : la grille est datée, pas au premier du mois courant.
    VALID_FROM = datetime(2026, 11, 3, 23, 0, tzinfo=UTC)

    # Relevé manuel des prix TTC (toutes taxes comprises) de la grille, 2026-12-15.
    # Prix bloqués jusqu'au 31/07/2029, hors évolution des taxes.
    # Source : GT-FD_Offre-Fixe-Sereine.pdf — le tableau de prix est une image,
    # pdfminer n'en extrait aucun texte : ces valeurs sont la seule source.
    # Abonnement mensuel par puissance ; kWh : deux tranches en BASE (3-6 kVA,
    # puis 9 kVA et plus), un seul tarif HP et un seul tarif HC en heures
    # creuses/pleines.
    FALLBACK_PRICES = {
        "FIXE_BASE": {
            3: {"subscription": 16.31, "kwh": 0.2475},
            6: {"subscription": 21.62, "kwh": 0.2475},
            9: {"subscription": 27.35, "kwh": 0.2464},
            12: {"subscription": 32.83, "kwh": 0.2464},
            15: {"subscription": 38.00, "kwh": 0.2464},
            18: {"subscription": 43.32, "kwh": 0.2464},
            24: {"subscription": 54.68, "kwh": 0.2464},
            30: {"subscription": 65.09, "kwh": 0.2464},
            36: {"subscription": 75.61, "kwh": 0.2464},
        },
        "FIXE_HC_HP": {
            3: {"subscription": 21.16, "hp": 0.2559, "hc": 0.2053},
            6: {"subscription": 21.62, "hp": 0.2559, "hc": 0.2053},
            9: {"subscription": 27.35, "hp": 0.2559, "hc": 0.2053},
            12: {"subscription": 32.83, "hp": 0.2559, "hc": 0.2053},
            15: {"subscription": 38.00, "hp": 0.2559, "hc": 0.2053},
            18: {"subscription": 43.33, "hp": 0.2559, "hc": 0.2053},
            24: {"subscription": 54.68, "hp": 0.2559, "hc": 0.2053},
            30: {"subscription": 65.11, "hp": 0.2559, "hc": 0.2053},
            36: {"subscription": 75.61, "hp": 0.2559, "hc": 0.2053},
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Priméo Énergie")
        # Use URLs from database if provided, otherwise use default
        self.scraper_urls = scraper_urls or [self.TARIFF_PDF_URL]

    def _candidate_urls(self) -> list[str]:
        """URLs à essayer, dans l'ordre : celles de la base d'abord, puis celle du code.

        Une URL morte en base (grille retirée du site, champ `scraper_urls` édité
        avant une mise à jour) ne condamne pas le scraper : l'URL du code, mise à
        jour avec la grille, sert de repli.
        """
        urls: list[str] = []
        for url in [*self.scraper_urls, self.TARIFF_PDF_URL]:
            if url and url not in urls:
                urls.append(url)
        return urls

    async def fetch_offers(self) -> List[OfferData]:
        """Vérifie que la grille est en ligne, puis construit les offres.

        Le téléchargement ne sert pas à lire les prix (tableau publié en image) : il
        confirme que la grille existe encore et renseigne `offer_url`. Les prix
        viennent toujours de `FALLBACK_PRICES`, donc `used_fallback` est vrai pour
        ce fournisseur — `fallback_reason` distingue « grille en ligne, prix relevés
        à la main » de « grille inaccessible ».
        """
        errors: list[str] = []
        offer_url: str | None = None

        for pdf_url in self._candidate_urls():
            try:
                async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                    response = await client.get(pdf_url)
            except Exception as e:
                errors.append(f"Téléchargement en échec ({pdf_url}) : {e}")
                continue

            if response.status_code != 200:
                errors.append(f"Grille inaccessible (HTTP {response.status_code}) : {pdf_url}")
                continue
            if not response.content.startswith(b"%PDF"):
                errors.append(f"Réponse non-PDF : {pdf_url}")
                continue

            offer_url = pdf_url
            errors.append("Tableau de prix en image dans la grille : prix relevés manuellement")
            self.logger.info(f"Grille Priméo Énergie en ligne : {pdf_url}")
            break

        # Grille atteinte (HTTP 200 + %PDF) : le site a été lu, même si les prix viennent du
        # relevé manuel — les absences sont alors présumées réelles (retrait MED-165).
        self.site_read = offer_url is not None

        fallback_offers = self._get_fallback_offers()
        if not fallback_offers:
            raise Exception(
                "Échec complet du scraping Priméo Énergie (aucun prix) : " + " | ".join(errors)
            )

        for offer in fallback_offers:
            offer.offer_url = offer_url

        self.used_fallback = True
        self.fallback_reason = " | ".join(errors) or "Relevé manuel des prix"
        self.logger.info(
            f"Successfully loaded {len(fallback_offers)} Priméo Énergie offers "
            f"from the manual price sheet ({self.fallback_reason})"
        )
        return fallback_offers

    def _get_fallback_offers(self) -> List[OfferData]:
        """Construit les offres à partir du relevé manuel `FALLBACK_PRICES`."""
        offers = []

        # BASE offers (Offre Fixe Sereine)
        for power, prices in self.FALLBACK_PRICES["FIXE_BASE"].items():
            offers.append(
                OfferData(
                    name=self.OFFER_NAME,
                    offer_type="BASE",
                    description=self._description(power),
                    subscription_price=prices["subscription"],
                    base_price=prices["kwh"],
                    power_kva=power,
                    valid_from=self.VALID_FROM,
                )
            )

        # HC/HP offers (Offre Fixe Sereine)
        for power, prices in self.FALLBACK_PRICES["FIXE_HC_HP"].items():
            offers.append(
                OfferData(
                    name=self.OFFER_NAME,
                    offer_type="HC_HP",
                    description=self._description(power),
                    subscription_price=prices["subscription"],
                    hp_price=prices["hp"],
                    hc_price=prices["hc"],
                    power_kva=power,
                    valid_from=self.VALID_FROM,
                )
            )

        return offers

    @staticmethod
    def _description(power: int) -> str:
        """Description affichée de la grille pour une puissance donnée."""
        return (
            f"Prix bloqué jusqu'au 31/07/2029 - Applicable depuis le 04/11/2026 - {power} kVA"
        )

    async def validate_data(self, offers: List[OfferData]) -> bool:
        """Validate Priméo Énergie offer data"""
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
                self.logger.error("HC_HP offer missing prices")
                return False

            if offer.power_kva not in [3, 6, 9, 12, 15, 18, 24, 30, 36]:
                self.logger.error(f"Invalid power: {offer.power_kva}")
                return False

        return True
