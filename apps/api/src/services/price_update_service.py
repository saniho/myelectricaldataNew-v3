"""Service for updating energy provider prices"""
from typing import Dict, List, Any
from datetime import datetime, UTC
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, text
import uuid
import logging

from ..models import EnergyProvider, EnergyOffer
from .price_scrapers import (
    EDFPriceScraper,
    EnercoopPriceScraper,
    TotalEnergiesPriceScraper,
    PrimeoEnergiePriceScraper,
    EngieScraper,
    AlpiqScraper,
    AlternaScraper,
    EkwateurScraper,
    OctopusScraper,
    MintEnergieScraper,
    OHMPriceScraper,
    LLUMPriceScraper,
    HappEPriceScraper,
    GazDeBordeauxPriceScraper,
    PlenitudePriceScraper,
    UrbanSolarPriceScraper,
)
from .price_scrapers.base import OfferData
from .offer_names import offer_line

logger = logging.getLogger(__name__)


def _parse_datetime(value: Any) -> datetime | None:
    """Reparse une date lue en SQL brut (`text()` ne convertit pas sur SQLite)."""
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


class PriceUpdateService:
    """Service to update energy provider prices from scrapers"""

    # Mapping of provider names to their scrapers
    SCRAPERS = {
        "EDF": EDFPriceScraper,
        "Enercoop": EnercoopPriceScraper,
        "TotalEnergies": TotalEnergiesPriceScraper,
        "Priméo Énergie": PrimeoEnergiePriceScraper,
        "Engie": EngieScraper,
        "ALPIQ": AlpiqScraper,
        "Alterna": AlternaScraper,
        "Ekwateur": EkwateurScraper,
        "Octopus": OctopusScraper,
        # Vattenfall absent volontairement (MED-166) : la marque a cessé de vendre en
        # France le 01/07/2026 (cession à Alterna énergie, `vattenfall.fr` redirige
        # intégralement vers `alterna-energie.fr`, plus aucune grille publiée). Son
        # scraper a été supprimé et ses 18 grilles fermées en `withdrawn` par la
        # migration `20261221_1100_...` : le rafraîchissement ne doit pas les rouvrir.
        "Mint Énergie": MintEnergieScraper,
        # New providers added in Phase 4 Étape B
        "OHM": OHMPriceScraper,
        "LLUM energie": LLUMPriceScraper,
        "Happ-e": HappEPriceScraper,
        "Gaz de Bordeaux": GazDeBordeauxPriceScraper,
        "Plenitude": PlenitudePriceScraper,
        "Urban Solar": UrbanSolarPriceScraper,
    }

    # Default provider info (website URLs)
    PROVIDER_DEFAULTS = {
        "EDF": {"website": "https://particulier.edf.fr"},
        "Enercoop": {"website": "https://www.enercoop.fr"},
        "TotalEnergies": {"website": "https://totalenergies.fr"},
        "Priméo Énergie": {"website": "https://www.primeo-energie.fr"},
        "Engie": {"website": "https://particuliers.engie.fr"},
        "ALPIQ": {"website": "https://particuliers.alpiq.fr"},
        "Alterna": {"website": "https://www.alterna-energie.fr"},
        "Ekwateur": {"website": "https://ekwateur.fr"},
        "Octopus": {"website": "https://octopusenergy.fr"},
        "Vattenfall": {"website": "https://www.vattenfall.fr"},
        # New providers defaults
        "OHM": {"website": "https://ohm-energie.com"},
        "LLUM energie": {"website": "https://www.llum.fr"},
        "Happ-e": {"website": "https://happ-e.fr"},
        "Gaz de Bordeaux": {"website": "https://gazdebordeaux.fr"},
        "Plenitude": {"website": "https://www.eniplenitude.fr"},
        "Urban Solar": {"website": "https://urbansolarenergy.fr"},
        "Mint Énergie": {"website": "https://www.mint-energie.com"},
    }

    def __init__(self, db: AsyncSession):
        self.db = db

    @classmethod
    def get_default_scraper_urls(cls, provider_name: str) -> list[str] | None:
        """Get default scraper URLs from the scraper class"""
        scraper_class = cls.SCRAPERS.get(provider_name)
        if not scraper_class:
            return None

        # Instantiate scraper with no URLs to get defaults
        scraper = scraper_class(scraper_urls=None)  # type: ignore
        return scraper.scraper_urls if hasattr(scraper, 'scraper_urls') else None

    async def update_all_providers(self, local_mode: bool = False) -> Dict[str, Any]:
        """
        Update prices for all providers

        Args:
            local_mode: MED-165 — voir `update_provider`

        Returns:
            Dict with update results for each provider
        """
        results = {}

        for provider_name in self.SCRAPERS.keys():
            try:
                result = await self.update_provider(provider_name, local_mode=local_mode)
                results[provider_name] = result
            except Exception as e:
                logger.error(f"Error updating {provider_name}: {str(e)}", exc_info=True)
                results[provider_name] = {"success": False, "error": str(e)}

        return results

    async def update_provider(
        self,
        provider_name: str,
        cached_offers: List[Dict[str, Any]] | None = None,
        local_mode: bool = False,
    ) -> Dict[str, Any]:
        """
        Update prices for a specific provider

        Args:
            provider_name: Name of the provider (EDF, Enercoop, TotalEnergies)
            cached_offers: Optional pre-scraped offers from preview (avoids re-scraping)
            local_mode: MED-165 — offres locales (mode client) : la base mélange les grilles du
                scraping, de la passerelle et des contributions, donc on ne remplace pas toutes les
                offres du fournisseur. Seules les grilles de même ligne de produit absentes du
                scraping sont fermées, et les offres existantes sont mises à jour en place.

        Returns:
            Dict with update results
        """
        if provider_name not in self.SCRAPERS:
            return {"success": False, "error": f"Unknown provider: {provider_name}"}

        logger.info(f"Starting price update for {provider_name}")

        try:
            # Get or create provider
            provider = await self._get_or_create_provider(provider_name)

            # True seulement si le site a été lu intégralement ce passage (MED-165) ;
            # le chemin « offres en cache » ne prouve rien sur le site.
            site_read = False
            # Lignes publiées mais non lues ce passage : ni présence ni absence (MED-165)
            unreadable_lines: set[tuple[str, str]] = set()

            # Use cached offers if provided, otherwise scrape
            if cached_offers:
                logger.info(f"Using {len(cached_offers)} cached offers for {provider_name}")
                offers = [self._offer_from_cache(offer) for offer in cached_offers]
            else:
                # Scrape prices (pass scraper_urls from database)
                scraper_class = self.SCRAPERS[provider_name]
                scraper = scraper_class(scraper_urls=provider.scraper_urls)  # type: ignore
                offers = await scraper.scrape()
                site_read = bool(getattr(scraper, "site_read", False))
                unreadable_lines = set(getattr(scraper, "unreadable_lines", set()) or set())

            if not offers:
                return {"success": False, "error": "No offers found", "offers_updated": 0}

            # Deactivate old offers
            if local_mode:
                # MED-165 : une grille n'est « remplacée » que si le site a été lu
                # intégralement ce passage. Un repli ou une lecture partielle ne prouve
                # rien sur l'absence d'une puissance ou d'une ligne : rien n'est fermé.
                if site_read:
                    await self._deactivate_superseded_local(
                        provider.id, offers, unreadable_lines
                    )
                else:
                    logger.info(
                        f"Lecture non concluante pour {provider_name} "
                        f"(repli ou lecture partielle) : aucune grille fermée"
                    )
            else:
                await self._deactivate_old_offers(provider.id)

            # Save new offers
            created_count = 0
            updated_count = 0

            for offer_data in offers:
                is_new = await self._save_offer(
                    provider.id, offer_data, local_mode=local_mode, record_sighting=site_read
                )
                if is_new:
                    created_count += 1
                else:
                    updated_count += 1

            # Détection automatique du retrait (MED-165) : seuls les produits jamais vus
            # lors d'une lecture live réussie du site sont fermés après N absences consécutives.
            closed_count = 0
            if local_mode and site_read:
                closed_count = await self._process_withdrawal_detection(
                    provider.id, offers, unreadable_lines
                )

            await self.db.commit()

            logger.info(
                f"Successfully updated {provider_name}: "
                f"{created_count} created, {updated_count} updated, {closed_count} closed"
            )

            return {
                "success": True,
                "provider": provider_name,
                "offers_created": created_count,
                "offers_updated": updated_count,
                "offers_closed": closed_count,
                "total_offers": len(offers),
                "updated_at": datetime.now(UTC).isoformat(),
            }

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Error updating {provider_name}: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _offer_from_cache(self, offer_dict: Dict[str, Any]) -> OfferData:
        """Convert cached offer dict back to OfferData, parsing ISO date strings"""
        # Parse ISO date strings back to datetime objects
        valid_from = None
        valid_to = None

        if offer_dict.get("valid_from"):
            try:
                # Use datetime.fromisoformat() - built-in since Python 3.7
                valid_from = datetime.fromisoformat(offer_dict["valid_from"])
            except (ValueError, TypeError):
                pass

        if offer_dict.get("valid_to"):
            try:
                valid_to = datetime.fromisoformat(offer_dict["valid_to"])
            except (ValueError, TypeError):
                pass

        return OfferData(
            name=offer_dict["name"],
            offer_type=offer_dict["offer_type"],
            description=offer_dict.get("description"),
            subscription_price=offer_dict.get("subscription_price", 0.0),
            base_price=offer_dict.get("base_price"),
            hc_price=offer_dict.get("hc_price"),
            hp_price=offer_dict.get("hp_price"),
            base_price_weekend=offer_dict.get("base_price_weekend"),
            hp_price_weekend=offer_dict.get("hp_price_weekend"),
            hc_price_weekend=offer_dict.get("hc_price_weekend"),
            tempo_blue_hc=offer_dict.get("tempo_blue_hc"),
            tempo_blue_hp=offer_dict.get("tempo_blue_hp"),
            tempo_white_hc=offer_dict.get("tempo_white_hc"),
            tempo_white_hp=offer_dict.get("tempo_white_hp"),
            tempo_red_hc=offer_dict.get("tempo_red_hc"),
            tempo_red_hp=offer_dict.get("tempo_red_hp"),
            ejp_normal=offer_dict.get("ejp_normal"),
            ejp_peak=offer_dict.get("ejp_peak"),
            hc_price_winter=offer_dict.get("hc_price_winter"),
            hp_price_winter=offer_dict.get("hp_price_winter"),
            hc_price_summer=offer_dict.get("hc_price_summer"),
            hp_price_summer=offer_dict.get("hp_price_summer"),
            peak_day_price=offer_dict.get("peak_day_price"),
            hc_schedules=offer_dict.get("hc_schedules"),
            power_kva=offer_dict.get("power_kva"),
            valid_from=valid_from,
            valid_to=valid_to,
            offer_url=offer_dict.get("offer_url"),
        )

    async def _get_or_create_provider(self, name: str) -> EnergyProvider:
        """Get existing provider or create new one with default values.

        La recherche ignore la casse : « Gaz de bordeaux » en base et « Gaz de Bordeaux »
        dans le registre des scrapers sont le même fournisseur — sans cela, chaque
        rafraîchissement créerait un second fournisseur sans offre.
        """
        result = await self.db.execute(
            select(EnergyProvider).where(EnergyProvider.name.ilike(name)).limit(1)
        )
        provider = result.scalar_one_or_none()

        # Get default values
        defaults = self.PROVIDER_DEFAULTS.get(name, {})
        default_urls = self.get_default_scraper_urls(name)

        if not provider:
            # Create new provider with defaults
            logger.info(f"Creating new provider: {name} with default URLs")
            provider = EnergyProvider(
                id=str(uuid.uuid4()),
                name=name,
                website=defaults.get("website"),
                scraper_urls=default_urls,
                is_active=True,
            )
            self.db.add(provider)
            await self.db.flush()
        else:
            # Update existing provider if scraper_urls is missing
            updated = False
            if not provider.scraper_urls and default_urls:
                provider.scraper_urls = default_urls
                updated = True
                logger.info(f"Updated provider {name} with default scraper URLs")
            if not provider.website and defaults.get("website"):
                provider.website = defaults.get("website")
                updated = True
            if updated:
                await self.db.flush()

        return provider

    async def _deactivate_old_offers(self, provider_id: str) -> None:
        """Mark all current offers as inactive (will be replaced by new ones)"""
        result = await self.db.execute(
            select(EnergyOffer).where(
                and_(
                    EnergyOffer.provider_id == provider_id,
                    EnergyOffer.is_active == True,  # noqa: E712
                    EnergyOffer.valid_to.is_(None),
                )
            )
        )
        old_offers = result.scalars().all()

        now = datetime.now(UTC)
        for offer in old_offers:
            offer.valid_to = now
            offer.is_active = False

        logger.info(f"Deactivated {len(old_offers)} old offers for provider {provider_id}")

    async def _deactivate_superseded_local(
        self,
        provider_id: str,
        offers: List[OfferData],
        unreadable_lines: set[tuple[str, str]] | None = None,
    ) -> None:
        """Ferme les grilles du fournisseur absentes du scraping local (MED-165).

        Le mode local ne remplace pas toutes les offres du fournisseur (règle serveur) : la base
        mélange des grilles de la passerelle, des contributions et du scraping. Seules les grilles
        de même ligne de produit (`offer_line`) et même type que quelque chose que le site propose
        encore, mais que le scraping ne renvoie plus, sont fermées — une grille d'une autre ligne
        (un autre produit du même fournisseur) n'est jamais touchée.

        N'est appelé que lorsque le site a été lu intégralement ce passage (`site_read`) : un
        repli ou une lecture partielle ne prouve rien sur l'absence d'une puissance. Les lignes
        de `unreadable_lines` (publiées mais non lues) sont exclues, comme dans la règle de
        retrait : ni présence ni absence.

        La clôture pose `valid_to` et `closure_reason` sans toucher `is_active`, comme le
        nettoyage MED-159.
        """
        scraped_lines: set[tuple[str, str]] = set()
        scraped_rows: set[tuple[str, str, int | None]] = set()
        for offer_data in offers:
            line = offer_line(offer_data.name) or (offer_data.name or "").strip().lower()
            scraped_lines.add((line, offer_data.offer_type))
            scraped_rows.add((offer_data.name, offer_data.offer_type, offer_data.power_kva))

        unreadable_keys: set[tuple[str, str]] = set()
        for name, offer_type in unreadable_lines or set():
            line = offer_line(name) or (name or "").strip().lower()
            if line and offer_type:
                unreadable_keys.add((line, offer_type))

        result = await self.db.execute(
            select(EnergyOffer).where(
                and_(
                    EnergyOffer.provider_id == provider_id,
                    EnergyOffer.is_active == True,  # noqa: E712
                    EnergyOffer.valid_to.is_(None),
                )
            )
        )
        now = datetime.now(UTC)
        closed = 0
        for offer in result.scalars().all():
            line = offer_line(offer.name) or (offer.name or "").strip().lower()
            if (line, offer.offer_type) not in scraped_lines:
                continue  # grille d'une autre ligne de produit : hors périmètre du scraping
            if (line, offer.offer_type) in unreadable_keys:
                continue  # ligne publiée mais non lue ce passage : on ne conclut rien
            if (offer.name, offer.offer_type, offer.power_kva) in scraped_rows:
                continue  # le site la propose encore
            offer.valid_to = now
            offer.closure_reason = "superseded"
            closed += 1

        if closed:
            logger.info(f"[LOCAL_OFFERS] Closed {closed} superseded offers for provider {provider_id}")

    async def _save_offer(
        self,
        provider_id: str,
        offer_data: OfferData,
        local_mode: bool = False,
        record_sighting: bool = False,
    ) -> bool:
        """
        Save or update an offer

        Args:
            provider_id: Provider ID
            offer_data: Offer data to save
            local_mode: MED-165 — met à jour en place, y compris une grille fermée que le site
                propose de nouveau (remise en service, `closure_reason` effacé).
            record_sighting: MED-165 — enregistrer la vue de cette ligne dans `offer_sightings`.
                Vrai seulement quand le site a réellement été lu ce passage (jamais depuis le
                cache) : le compteur d'absences de la règle de retrait ne s'appuie que sur
                des vues constatées sur le site.

        Returns:
            bool: True if new offer created, False if updated
        """
        # Check if similar offer exists
        query = select(EnergyOffer).where(
            and_(
                EnergyOffer.provider_id == provider_id,
                EnergyOffer.name == offer_data.name,
                EnergyOffer.offer_type == offer_data.offer_type,
                EnergyOffer.power_kva == offer_data.power_kva,
            )
        )
        if local_mode:
            # Toutes les grilles équivalentes. Une grille fermée garde `is_active=True`
            # (MED-159 : la clôture ne touche pas `is_active`) : le tri porte donc sur
            # `valid_to` — la grille encore ouverte passe avant une version fermée, sinon
            # la version fermée serait rééquipotentielle, réécrite avec les valeurs du
            # site et réactivée à côté de l'active (doublon). À égalité d'ouverture, la
            # plus récemment mise à jour.
            query = query.order_by(
                EnergyOffer.valid_to.is_(None).desc(), EnergyOffer.updated_at.desc()
            ).limit(1)
            result = await self.db.execute(query)
            existing_offer = result.scalars().first()
        else:
            result = await self.db.execute(
                query.where(EnergyOffer.is_active == True)  # noqa: E712
            )
            existing_offer = result.scalar_one_or_none()

        if existing_offer:
            # Update existing offer
            for key, value in offer_data.to_dict().items():
                if hasattr(existing_offer, key):
                    setattr(existing_offer, key, value)
            if local_mode:
                # Grille fermée que le site propose à nouveau : elle redevient courante
                existing_offer.closure_reason = None
            existing_offer.updated_at = datetime.now(UTC)

            # Enregistre la vue de cette ligne lors d'un scraping réussi (MED-165)
            if record_sighting:
                await self._upsert_sighting(provider_id, offer_data)

            logger.debug(f"Updated offer: {offer_data.name}")
            return False
        else:
            # Create new offer
            offer = EnergyOffer(
                id=str(uuid.uuid4()),
                provider_id=provider_id,
                **offer_data.to_dict(),
            )
            self.db.add(offer)

            # Enregistre la vue de cette nouvelle ligne (MED-165)
            if record_sighting:
                await self._upsert_sighting(provider_id, offer_data)

            logger.debug(f"Created offer: {offer_data.name}")
            return True

    async def _upsert_sighting(self, provider_id: str, offer_data: OfferData) -> None:
        """Enregistre (ou met à jour) la vue d'une ligne de produit lors d'un scraping réussi (MED-165).

        Seules les lignes vues par le scraper sont candidates à la fermeture automatique :
        cela protège les contributions utilisateur et les lignes jamais produites par un scraper.
        La clé est `(offer_line, offer_type)` : une puissance retirée du site retire toute la ligne.
        """
        line = offer_line(offer_data.name) or (offer_data.name or "").strip().lower()
        now = datetime.now(UTC)

        # Upsert dans offer_sightings (table créée par la migration f7a8b9c0d1e2)
        await self.db.execute(
            text(
                """
                INSERT INTO offer_sightings (provider_id, offer_line, offer_type,
                                             last_seen_at, miss_count, first_missed_at)
                VALUES (:provider_id, :offer_line, :offer_type, :last_seen_at, 0, NULL)
                ON CONFLICT (provider_id, offer_line, offer_type) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at,
                    miss_count = 0,
                    first_missed_at = NULL,
                    last_missed_at = NULL
                """
            ),
            {
                "provider_id": provider_id,
                "offer_line": line,
                "offer_type": offer_data.offer_type,
                "last_seen_at": now,
            },
        )

    async def _process_withdrawal_detection(
        self,
        provider_id: str,
        offers: List[OfferData],
        unreadable_lines: set[tuple[str, str]] | None = None,
    ) -> int:
        """Détection automatique des offres retirées du site (MED-165, règle « absente du site »).

        Pour chaque ligne de produit (`offer_line` + `offer_type`) active en base mais absente
        du scraping courant :
        - si la ligne a déjà été vue au moins une fois lors d'un scraping réussi,
          on incrémente `miss_count` ;
        - à 3 absences consécutives, toutes les grilles de la ligne sont fermées avec
          `closure_reason="withdrawn"` (motif « retirées du site ») ;
        - si la ligne réapparaît, `miss_count` repart à 0 et les grilles sont réactivées.

        `unreadable_lines` (nom, offer_type) sont des lignes dont la grille est publiée sur
        le site mais n'a pas pu être lue ce passage : ni présence ni absence ne sont
        prouvées, on ne compte ni ne remise rien pour elles.

        N'est appelé que lorsque le scraping a réussi sur TOUTES les sources du fournisseur
        (`site_read`) : une lecture partielle ou un repli ne prouve rien sur l'absence.
        Ne ferme jamais les contributions utilisateur ni les lignes jamais vues par un
        scraper (pas de sighting = hors périmètre).
        Retourne le nombre d'offres fermées.
        """
        now = datetime.now(UTC)
        closed = 0

        # Lignes présentes sur le site lors de ce scraping réussi
        scraped_lines: set[tuple[str, str]] = set()
        for offer_data in offers:
            line = offer_line(offer_data.name) or (offer_data.name or "").strip().lower()
            scraped_lines.add((line, offer_data.offer_type))

        # Lignes publiées mais non lues ce passage : hors de la règle
        unreadable_keys: set[tuple[str, str]] = set()
        for name, offer_type in unreadable_lines or set():
            line = offer_line(name) or (name or "").strip().lower()
            if line and offer_type:
                unreadable_keys.add((line, offer_type))

        # Offres actives de ce fournisseur
        result = await self.db.execute(
            select(EnergyOffer).where(
                and_(
                    EnergyOffer.provider_id == provider_id,
                    EnergyOffer.is_active == True,  # noqa: E712
                    EnergyOffer.valid_to.is_(None),
                )
            )
        )
        active_offers = list(result.scalars().all())

        # Lignes déjà vues par le passé pour ce fournisseur (table offer_sightings).
        # `text()` ne convertit pas les dates sur SQLite : on les reparse en datetime.
        sightings_rows = await self.db.execute(
            text(
                "SELECT offer_line, offer_type, miss_count, first_missed_at, last_missed_at "
                "FROM offer_sightings WHERE provider_id = :provider_id"
            ),
            {"provider_id": provider_id},
        )
        sightings: dict[tuple[str, str], Dict[str, Any]] = {}
        for row in sightings_rows.all():
            sightings[(row.offer_line, row.offer_type)] = {
                "miss_count": row.miss_count,
                "first_missed_at": _parse_datetime(row.first_missed_at),
                "last_missed_at": _parse_datetime(row.last_missed_at),
            }

        # Regroupe les offres actives par ligne de produit
        by_line: dict[tuple[str, str], list[EnergyOffer]] = {}
        for offer in active_offers:
            line = offer_line(offer.name) or (offer.name or "").strip().lower()
            by_line.setdefault((line, offer.offer_type), []).append(offer)

        for key, offers_of_line in by_line.items():
            if key in scraped_lines:
                # Ligne proposée par le site : on remet le compteur d'absence à zéro,
                # et on rouvre une ligne fermée par retrait (réapparition).
                sighting = sightings.get(key)
                if sighting is not None and sighting["miss_count"] > 0:
                    await self.db.execute(
                        text(
                            "UPDATE offer_sightings SET last_seen_at = :now, "
                            "miss_count = 0, first_missed_at = NULL, last_missed_at = NULL "
                            "WHERE provider_id = :provider_id AND offer_line = :offer_line "
                            "AND offer_type = :offer_type"
                        ),
                        {
                            "now": now,
                            "provider_id": provider_id,
                            "offer_line": key[0],
                            "offer_type": key[1],
                        },
                    )
                    for offer in offers_of_line:
                        if offer.closure_reason == "withdrawn":
                            offer.closure_reason = None
                            offer.valid_to = None
                            offer.is_active = True
                continue

            if key in unreadable_keys:
                # Grille publiée mais non lisible ce passage : ni presence ni absence.
                continue

            sighting = sightings.get(key)
            if sighting is None:
                # Ligne jamais vue par un scraping réussi : contribution utilisateur ou
                # grille jamais produite par le scraper — hors périmètre de la règle.
                continue

            # Absence confirmée : une absence par jour maximum, pour qu'un rafraîchissement
            # manuel répété ne ferme pas une ligne en quelques minutes.
            last_missed = sighting["last_missed_at"]
            deja_comptee_aujourdhui = last_missed is not None and last_missed.date() == now.date()
            if deja_comptee_aujourdhui:
                new_miss_count = sighting["miss_count"]
            else:
                new_miss_count = sighting["miss_count"] + 1
                await self.db.execute(
                    text(
                        "UPDATE offer_sightings SET miss_count = :miss_count, "
                        "first_missed_at = :first_missed_at, last_missed_at = :last_missed_at "
                        "WHERE provider_id = :provider_id AND offer_line = :offer_line "
                        "AND offer_type = :offer_type"
                    ),
                    {
                        "miss_count": new_miss_count,
                        "first_missed_at": sighting["first_missed_at"] or now,
                        "last_missed_at": now,
                        "provider_id": provider_id,
                        "offer_line": key[0],
                        "offer_type": key[1],
                    },
                )

            # 3 absences consécutives : la ligne n'est plus vendue sur le site
            if new_miss_count >= 3:
                for offer in offers_of_line:
                    offer.valid_to = now
                    offer.closure_reason = "withdrawn"
                    offer.is_active = False
                    closed += 1
                logger.info(
                    f"[LOCAL_OFFERS] Closed {len(offers_of_line)} withdrawn offer(s) "
                    f"({offers_of_line[0].name}) for provider {provider_id} "
                    f"after {new_miss_count} consecutive misses"
                )

        return closed

    async def get_active_offers(self, provider_name: str | None = None) -> List[EnergyOffer]:
        """
        Get all active offers, optionally filtered by provider

        Args:
            provider_name: Optional provider name filter

        Returns:
            List of active offers
        """
        query = select(EnergyOffer).where(EnergyOffer.is_active == True)  # noqa: E712

        if provider_name:
            result = await self.db.execute(select(EnergyProvider).where(EnergyProvider.name == provider_name))
            provider = result.scalar_one_or_none()
            if provider:
                query = query.where(EnergyOffer.provider_id == provider.id)

        result = await self.db.execute(query.order_by(EnergyOffer.name))
        return list(result.scalars().all())  # type: ignore

    async def preview_provider_update(self, provider_name: str) -> Dict[str, Any]:
        """
        Preview what would happen when updating a provider (DRY RUN - no DB changes)

        Args:
            provider_name: Name of the provider (EDF, Enercoop, TotalEnergies)

        Returns:
            Dict with preview results
        """
        if provider_name not in self.SCRAPERS:
            return {"success": False, "error": f"Unknown provider: {provider_name}"}

        logger.info(f"Starting preview for {provider_name}")

        try:
            # Get existing provider (without creating)
            result = await self.db.execute(
                select(EnergyProvider).where(EnergyProvider.name == provider_name)
            )
            provider = result.scalar_one_or_none()

            if not provider:
                # Provider doesn't exist yet
                logger.info(f"Provider {provider_name} does not exist yet")
                current_offers = []
            else:
                # Get current active offers
                current_result = await self.db.execute(
                    select(EnergyOffer).where(
                        and_(
                            EnergyOffer.provider_id == provider.id,
                            EnergyOffer.is_active == True,  # noqa: E712
                        )
                    )
                )
                current_offers = list(current_result.scalars().all())

            # Scrape new offers (WITHOUT saving)
            scraper_class = self.SCRAPERS[provider_name]
            scraper = scraper_class()  # type: ignore
            scraped_offers = await scraper.scrape()

            if not scraped_offers:
                return {
                    "success": False,
                    "error": "No offers found from scraper",
                    "offers_to_create": [],
                    "offers_to_update": [],
                    "offers_to_deactivate": []
                }

            # Compare current offers with scraped offers
            offers_to_create = []
            offers_to_update = []
            matched_current_offers = set()

            for scraped_offer in scraped_offers:
                # Try to find matching current offer
                matching_offer = None
                for current_offer in current_offers:
                    if (
                        current_offer.name == scraped_offer.name
                        and current_offer.offer_type == scraped_offer.offer_type
                        and current_offer.power_kva == scraped_offer.power_kva
                    ):
                        matching_offer = current_offer
                        matched_current_offers.add(current_offer.id)
                        break

                if matching_offer:
                    # Check if there are differences (would be updated)
                    diff = self._get_offer_diff(matching_offer, scraped_offer)
                    if diff:
                        offers_to_update.append({
                            "id": matching_offer.id,
                            "name": matching_offer.name,
                            "offer_type": matching_offer.offer_type,
                            "power_kva": matching_offer.power_kva,
                            "current": self._offer_to_dict(matching_offer),
                            "new": scraped_offer.to_dict(for_json=True),
                            "changes": diff
                        })
                else:
                    # New offer to create
                    offers_to_create.append(scraped_offer.to_dict(for_json=True))

            # Offers to deactivate (current offers not matched)
            offers_to_deactivate = []
            for current_offer in current_offers:
                if current_offer.id not in matched_current_offers:
                    offers_to_deactivate.append({
                        "id": current_offer.id,
                        "name": current_offer.name,
                        "offer_type": current_offer.offer_type,
                        "power_kva": current_offer.power_kva,
                        "subscription_price": current_offer.subscription_price,
                        "base_price": current_offer.base_price,
                        "hc_price": current_offer.hc_price,
                        "hp_price": current_offer.hp_price,
                    })

            logger.info(
                f"Preview for {provider_name}: "
                f"{len(offers_to_create)} to create, "
                f"{len(offers_to_update)} to update, "
                f"{len(offers_to_deactivate)} to deactivate"
            )

            # Convert all scraped offers to dict for caching (JSON serializable)
            all_scraped_offers = [offer.to_dict(for_json=True) for offer in scraped_offers]

            return {
                "success": True,
                "provider": provider_name,
                "offers_to_create": offers_to_create,
                "offers_to_update": offers_to_update,
                "offers_to_deactivate": offers_to_deactivate,
                "scraped_offers": all_scraped_offers,  # All scraped offers for caching
                "used_fallback": scraper.used_fallback,
                "fallback_reason": scraper.fallback_reason,
                "summary": {
                    "total_current": len(current_offers),
                    "total_scraped": len(scraped_offers),
                    "new": len(offers_to_create),
                    "updated": len(offers_to_update),
                    "deactivated": len(offers_to_deactivate),
                }
            }

        except Exception as e:
            logger.error(f"Error previewing {provider_name}: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _get_offer_diff(self, current_offer: EnergyOffer, scraped_offer: OfferData) -> Dict[str, Any]:
        """
        Compare current offer with scraped offer and return differences

        Args:
            current_offer: Current offer from database
            scraped_offer: Scraped offer data

        Returns:
            Dict of fields that changed {field_name: {"old": value, "new": value}}
        """
        diff: Dict[str, Any] = {}
        scraped_dict = scraped_offer.to_dict()

        # Fields to compare
        comparable_fields = [
            "description", "subscription_price", "base_price", "hc_price", "hp_price",
            "base_price_weekend", "hp_price_weekend", "hc_price_weekend",
            "tempo_blue_hc", "tempo_blue_hp", "tempo_white_hc", "tempo_white_hp",
            "tempo_red_hc", "tempo_red_hp", "ejp_normal", "ejp_peak",
            "hc_price_winter", "hp_price_winter", "hc_price_summer", "hp_price_summer",
            "peak_day_price", "hc_schedules"
        ]

        # Price fields that should use tolerance comparison (avoid float precision issues)
        price_fields = {
            "subscription_price", "base_price", "hc_price", "hp_price",
            "base_price_weekend", "hp_price_weekend", "hc_price_weekend",
            "tempo_blue_hc", "tempo_blue_hp", "tempo_white_hc", "tempo_white_hp",
            "tempo_red_hc", "tempo_red_hp", "ejp_normal", "ejp_peak",
            "hc_price_winter", "hp_price_winter", "hc_price_summer", "hp_price_summer",
            "peak_day_price"
        }

        # Tolerance for price comparison (0.00001 = 0.001 centime)
        PRICE_TOLERANCE = 0.00001

        for field in comparable_fields:
            current_value = getattr(current_offer, field, None)
            new_value = scraped_dict.get(field)

            # Handle None vs 0.0 comparison for numeric fields
            if (current_value is None or current_value == 0.0) and (new_value is None or new_value == 0.0):
                continue

            # For price fields, use tolerance comparison to avoid float precision issues
            if field in price_fields:
                # Convert to float for comparison
                current_float = float(current_value) if current_value is not None else 0.0
                new_float = float(new_value) if new_value is not None else 0.0

                # If difference is below tolerance, consider them equal
                if abs(current_float - new_float) < PRICE_TOLERANCE:
                    continue

                diff[field] = {  # type: ignore[dict-item]
                    "old": current_float,
                    "new": new_float
                }
            else:
                # For non-price fields, use exact comparison
                if current_value != new_value:
                    diff[field] = {  # type: ignore[dict-item]
                        "old": current_value,
                        "new": new_value
                    }

        return diff

    def _offer_to_dict(self, offer: EnergyOffer) -> Dict[str, Any]:
        """Convert EnergyOffer model to dict for comparison"""
        return {
            "name": offer.name,
            "offer_type": offer.offer_type,
            "description": offer.description,
            "subscription_price": offer.subscription_price,
            "base_price": offer.base_price,
            "hc_price": offer.hc_price,
            "hp_price": offer.hp_price,
            "base_price_weekend": offer.base_price_weekend,
            "hp_price_weekend": offer.hp_price_weekend,
            "hc_price_weekend": offer.hc_price_weekend,
            "tempo_blue_hc": offer.tempo_blue_hc,
            "tempo_blue_hp": offer.tempo_blue_hp,
            "tempo_white_hc": offer.tempo_white_hc,
            "tempo_white_hp": offer.tempo_white_hp,
            "tempo_red_hc": offer.tempo_red_hc,
            "tempo_red_hp": offer.tempo_red_hp,
            "ejp_normal": offer.ejp_normal,
            "ejp_peak": offer.ejp_peak,
            "hc_price_winter": offer.hc_price_winter,
            "hp_price_winter": offer.hp_price_winter,
            "hc_price_summer": offer.hc_price_summer,
            "hp_price_summer": offer.hp_price_summer,
            "peak_day_price": offer.peak_day_price,
            "hc_schedules": offer.hc_schedules,
            "power_kva": offer.power_kva,
        }
