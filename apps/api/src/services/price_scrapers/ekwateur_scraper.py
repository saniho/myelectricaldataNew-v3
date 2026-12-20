"""Ekwateur price scraper - Fetches current offers and documented tariff grid.

Ekwateur ne commercialise plus qu'une seule gamme d'électricité aux particuliers,
déclinée en deux offres à prix fixe pendant 1 an, affichées sur
``https://ekwateur.fr/electricite-verte/`` :

- ``Offre 100% européenne`` (Garanties d'Origine européennes)
- ``Offre 100% française`` (Garanties d'Origine françaises)

Le site n'expose plus les prix dans le HTML ni dans un JSON public (la grille
tarifaire est réservée à l'espace client / au parcours de souscription). Les noms
commercialisés sont donc lus en direct sur la page des offres, tandis que les
prix viennent de la grille TTC documentée du 01/10/2026 ci-dessous, identique aux
lignes déjà publiées en base. Le relevé est daté et vérifié par les tests.

Historique : l'ancien scraper lisait deux tableaux HTML de la page
``/prix-kwh-electricite-abonnement-ekwateur/`` (offre « Électricité verte - Prix
fixe »). Cette page n'affiche plus aucun prix et les anciennes offres
(« Electricité 100% verte fixe/variable », « Voiture Électrique ») ne figurent
plus sur la page des offres.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import List

import httpx
from bs4 import BeautifulSoup

from .base import BasePriceScraper, OfferData


class EkwateurScraper(BasePriceScraper):
    """Scraper des offres Ekwateur réellement commercialisées."""

    # Page officielle des offres d'électricité (source des noms commercialisés).
    OFFERS_PAGE_URL = "https://ekwateur.fr/electricite-verte/"

    # Noms exacts affichés sur la page des offres.
    OFFER_NAMES = ("Offre 100% européenne", "Offre 100% française")

    # Grille TTC applicable au 01/10/2026 (00:00 Europe/Paris = 2026-09-30 22:00 UTC).
    VALID_FROM = datetime(2026, 9, 30, 22, 0, tzinfo=UTC)

    # Abonnement mensuel TTC (€/mois), identique au tarif réglementé pour les deux offres.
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

    # Grille TTC par offre (prix du kWh, hors abonnement).
    # - BASE : un tarif par palier de puissance (3-6 kVA puis 9-36 kVA).
    # - HC_HP : un tarif Heures Pleines et un tarif Heures Creuses par puissance.
    TARIFF_GRID = {
        "Offre 100% européenne": {
            "BASE": {
                3: 0.17534,
                6: 0.17534,
                9: 0.19082,
                12: 0.19082,
                15: 0.19082,
                18: 0.19082,
                24: 0.19082,
                30: 0.19082,
                36: 0.19082,
            },
            "HC_HP": {
                3: (0.21878, 0.17174),
                6: (0.21878, 0.17174),
                9: (0.21878, 0.17174),
                12: (0.21878, 0.17174),
                15: (0.21878, 0.17174),
                18: (0.21878, 0.17174),
                24: (0.21878, 0.17174),
                30: (0.21878, 0.17174),
                36: (0.21878, 0.17174),
            },
        },
        "Offre 100% française": {
            "BASE": {
                3: 0.1838,
                6: 0.1838,
                9: 0.1906,
                12: 0.1906,
                15: 0.1906,
                18: 0.1906,
                24: 0.1906,
                30: 0.1906,
                36: 0.1906,
            },
            "HC_HP": {
                3: (0.2173, 0.1732),
                6: (0.2173, 0.1732),
                9: (0.2173, 0.1732),
                12: (0.2173, 0.1732),
                15: (0.2173, 0.1732),
                18: (0.2173, 0.1732),
                24: (0.2173, 0.1732),
                30: (0.2173, 0.1732),
                36: (0.2173, 0.1732),
            },
        },
    }

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Ekwateur")
        # Use URLs from database if provided, otherwise use default
        self.scraper_urls = scraper_urls or [self.OFFERS_PAGE_URL]

    def _candidate_urls(self) -> list[str]:
        """URLs à essayer : celles de la base puis la page officielle du code."""
        urls: list[str] = []
        for url in [*self.scraper_urls, self.OFFERS_PAGE_URL]:
            if url and url not in urls:
                urls.append(url)
        return urls

    async def fetch_offers(self) -> List[OfferData]:
        """Lit la page des offres, vérifie les noms vendus et applique la grille datée."""
        errors: list[str] = []
        page_url: str | None = None
        page_html: str | None = None

        for url in self._candidate_urls():
            try:
                async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                    response = await client.get(url)
                if response.status_code != 200:
                    error_msg = (
                        f"Échec du téléchargement de la page Ekwateur "
                        f"(HTTP {response.status_code}) : {url}"
                    )
                    self.logger.warning(error_msg)
                    errors.append(error_msg)
                    continue
                page_url = url
                page_html = response.text
                break
            except Exception as e:  # pragma: no cover - réseau
                error_msg = f"Erreur lors du scraping du site Ekwateur ({url}) : {e}"
                self.logger.warning(error_msg)
                errors.append(error_msg)

        if page_html is not None:
            live_names = self._extract_live_offer_names(page_html)
            if live_names:
                offers = self._build_offers(live_names)
                for offer in offers:
                    offer.offer_url = page_url
                # La page a bien été lue (les noms vendus sont constatés en direct) :
                # les absences d'anciennes offres sont donc réelles (retrait MED-165).
                self.site_read = True
                # Les prix, eux, viennent de la grille documentée : le site n'affiche
                # plus de prix (même mécanisme que Priméo pour une grille en image).
                self.used_fallback = True
                self.fallback_reason = (
                    "Prix issus de la grille TTC documentée du 01/10/2026 "
                    "(le site n'affiche pas les prix)"
                )
                self.logger.info(
                    f"Successfully scraped {len(offers)} Ekwateur offers "
                    f"({', '.join(live_names)}) from {page_url}"
                )
                return offers

            # Page lue mais aucune offre attendue : on ne ressuscite pas d'anciens noms.
            error_msg = (
                "Page Ekwateur lue mais aucune offre attendue trouvée "
                f"({', '.join(self.OFFER_NAMES)}) : {page_url}"
            )
            self.logger.warning(error_msg)
            errors.append(error_msg)
            # Ne pas produire d'offres à partir d'une page qui ne les propose plus.
            return []

        # Site momentanément inaccessible : on conserve la grille documentée avec les
        # noms connus, sans marquer le site comme lu (aucune détection de retrait).
        self.logger.warning(
            f"Using documented grid for Ekwateur due to errors: {' | '.join(errors)}"
        )
        offers = self._build_offers(self.OFFER_NAMES)
        self.used_fallback = True
        self.fallback_reason = " | ".join(errors) or "Relevé manuel de la grille"
        return offers

    def _extract_live_offer_names(self, html: str) -> list[str]:
        """Extrait les offres Ekwateur présentes sur la page des offres."""
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" "))
        return [name for name in self.OFFER_NAMES if name in text]

    def _build_offers(self, names: list[str] | tuple[str, ...]) -> List[OfferData]:
        """Construit les offres BASE et HC/HP pour les noms commercialisés donnés."""
        offers: List[OfferData] = []
        for name in names:
            grid = self.TARIFF_GRID.get(name)
            if not grid:
                continue
            for power in sorted(self.SUBSCRIPTIONS):
                offers.append(
                    OfferData(
                        name=name,
                        offer_type="BASE",
                        description=(
                            f"{name} - Option Base - {power} kVA - Prix fixe 1 an - Prix TTC"
                        ),
                        subscription_price=self.SUBSCRIPTIONS[power],
                        base_price=grid["BASE"][power],
                        power_kva=power,
                        valid_from=self.VALID_FROM,
                    )
                )
            for power in sorted(self.SUBSCRIPTIONS):
                hp, hc = grid["HC_HP"][power]
                offers.append(
                    OfferData(
                        name=name,
                        offer_type="HC_HP",
                        description=(
                            f"{name} - Heures Pleines/Heures Creuses - {power} kVA - "
                            "Prix fixe 1 an - Prix TTC"
                        ),
                        subscription_price=self.SUBSCRIPTIONS[power],
                        hp_price=hp,
                        hc_price=hc,
                        power_kva=power,
                        valid_from=self.VALID_FROM,
                    )
                )
        return offers

    async def validate_data(self, offers: List[OfferData]) -> bool:
        """Validate Ekwateur offer data"""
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

            if offer.power_kva not in self.SUBSCRIPTIONS:
                self.logger.error(f"Invalid power for Ekwateur: {offer.power_kva}")
                return False

        return True
