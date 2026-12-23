"""Offres locales : les prix viennent des scrapers locaux, pas de la passerelle (MED-165).

Avec `LOCAL_OFFERS_ENABLED`, la synchro miroir des fournisseurs et des offres est ignorée, un
passage rafraîchit les grilles des fournisseurs scrapeables puis clôt celles remplacées sur leur
ligne de produit. Sans le drapeau, rien ne change : c'est le miroir de la passerelle comme avant.
"""
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import settings
from src.models import Base, EnergyOffer, EnergyProvider, OfferLineSighting
from src.routers.energy_offers import offers_local_refresh, offers_local_status, offers_stats
from src.scheduler import GATEWAY_JITTER_SECONDS, SyncScheduler
from src.services import local_offers
from src.services.local_offers import refresh, status
from src.services.price_scrapers.base import OfferData
from src.services.price_update_service import PriceUpdateService
from src.services.sync import SyncService

MAINTENANT = datetime(2026, 12, 13, 12, tzinfo=UTC)
USER = SimpleNamespace(id="user-1")


@pytest.fixture
async def engine(tmp_path) -> AsyncIterator:
    """Base SQLite partagée : les sessions du test et du rafraîchissement doivent se voir."""
    eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'offres_locales.db'}")
    tables = [EnergyProvider.__table__, EnergyOffer.__table__, OfferLineSighting.__table__]
    async with eng.begin() as conn:
        await conn.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine) -> AsyncIterator[AsyncSession]:
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session


@pytest.fixture(autouse=True)
def etat_du_passeur():
    """État du rafraîchissement : variable de module, remise à zéro entre deux tests."""
    def neuf() -> None:
        local_offers._state.update(
            refreshing=False,
            started_at=None,
            finished_at=None,
            results=None,
            closed=None,
            error=None,
        )

    neuf()
    yield
    neuf()


@pytest.fixture
def mode_local(monkeypatch):
    """LOCAL_OFFERS_ENABLED levé (mode client par défaut dans les tests)."""
    monkeypatch.setattr(settings, "LOCAL_OFFERS_ENABLED", True)


async def fournisseur(db: AsyncSession, nom: str = "EDF") -> EnergyProvider:
    provider = EnergyProvider(name=nom)
    db.add(provider)
    await db.commit()
    return provider


def grille(
    provider: EnergyProvider,
    nom: str,
    offer_type: str = "BASE",
    kva: int | None = 6,
    **kwargs,
) -> EnergyOffer:
    return EnergyOffer(
        provider_id=provider.id,
        name=nom,
        offer_type=offer_type,
        power_kva=kva,
        subscription_price=12.0,
        base_price=0.25,
        valid_from=kwargs.pop("valid_from", datetime(2026, 6, 1, tzinfo=UTC)),
        price_updated_at=kwargs.pop("price_updated_at", MAINTENANT - timedelta(days=200)),
        **kwargs,
    )


async def compte(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(EnergyOffer))).scalar_one()


class FauxScraper:
    """Scraper de test : renvoie `offres` sans toucher au réseau."""

    offres: list[OfferData] = []
    # True = le site a été lu complètement (les absences sont alors des preuves)
    site_read: bool = True
    # Lignes publiées mais non lues ce passage (grille rasterisée…) : ni présence ni absence
    unreadable_lines: set[tuple[str, str]] = set()

    def __init__(self, scraper_urls=None):
        self.scraper_urls = scraper_urls

    async def scrape(self) -> list[OfferData]:
        return list(self.offres)


# --- Drapeau et synchro ------------------------------------------------------


def test_le_mode_local_repond_au_drapeau_et_au_mode():
    assert settings.LOCAL_OFFERS_ENABLED is False
    assert settings.local_offers is False

    settings.LOCAL_OFFERS_ENABLED = True
    try:
        assert settings.local_offers is True  # mode client
        settings.SERVER_MODE = True
        assert settings.local_offers is False  # la passerelle a ses propres scrapers
    finally:
        settings.LOCAL_OFFERS_ENABLED = False
        settings.SERVER_MODE = False


async def test_hors_mode_local_le_statut_le_signale():
    assert status()["enabled"] is False
    assert (await offers_local_status()).data["enabled"] is False


async def test_le_refresh_local_refuse_sans_le_drapeau():
    result = await refresh()
    assert result["success"] is False
    assert "désactivées" in result["error"]
    assert status()["refreshing"] is False


async def test_la_synchro_passerelle_est_ignoree_en_mode_local(db, mode_local):
    """Fournisseurs comme offres : la passerelle n'est pas interrogée, sinon elle écraserait."""
    service = SyncService(db)
    service.adapter = MagicMock()
    service.adapter.get_energy_offers.return_value = {"success": True, "data": []}
    service.adapter.get_energy_providers.return_value = {"success": True, "data": []}

    providers = await service.sync_energy_providers()
    offers = await service.sync_energy_offers()

    assert providers["skipped"] is True and providers["local_mode"] is True
    assert offers["skipped"] is True and offers["local_mode"] is True
    service.adapter.get_energy_providers.assert_not_called()
    service.adapter.get_energy_offers.assert_not_called()


async def test_sans_le_drapeau_la_synchro_passerelle_tourne(db):
    service = SyncService(db)
    service.adapter = MagicMock()
    service.adapter.get_energy_providers.return_value = {"success": True, "data": []}

    providers = await service.sync_energy_providers()

    assert "skipped" not in providers
    service.adapter.get_energy_providers.assert_called_once()


# --- Passage de rafraîchissement --------------------------------------------


async def test_le_refresh_rafraichit_puis_clot_les_grilles_remplacees(db, engine, mode_local, monkeypatch):
    edf = await fournisseur(db)
    ancienne = grille(edf, "Ecodigo Elec Juillet 2026", valid_from=datetime(2026, 6, 30, tzinfo=UTC))
    successeur = grille(
        edf, "Ecodigo Elec Septembre 2026",
        valid_from=datetime(2026, 9, 1, tzinfo=UTC),
        price_updated_at=MAINTENANT - timedelta(days=7),
    )
    db.add_all([ancienne, successeur])
    await db.commit()

    class FauxService:
        def __init__(self, session):
            self.db = session

        async def update_all_providers(self, local_mode: bool = False):
            assert local_mode is True
            return {"EDF": {"success": True, "offers_created": 1, "offers_updated": 0}}

    monkeypatch.setattr("src.services.price_update_service.PriceUpdateService", FauxService)
    monkeypatch.setattr(
        "src.models.database.async_session_maker",
        async_sessionmaker(engine, expire_on_commit=False),
    )

    result = await refresh()

    assert result["success"] is True
    assert result["refreshed"] == 1
    assert result["closed"] == {"superseded": 1, "period": 0, "withdrawn": 0}
    # Le passage a travaillé dans sa propre session : on relit la ligne du test
    await db.refresh(ancienne)
    await db.refresh(successeur)
    assert ancienne.valid_to is not None
    assert ancienne.closure_reason == "superseded"
    assert ancienne.is_active is True  # MED-159 : la clôture ne touche pas is_active
    assert successeur.valid_to is None

    etat = status()
    assert etat["refreshing"] is False
    assert etat["finished_at"] is not None
    assert etat["providers"][0] == {
        "name": "EDF", "success": True, "offers_created": 1, "offers_updated": 0, "error": None,
    }


async def test_un_second_passage_attend_le_premier(mode_local):
    async with local_offers._refresh_lock:
        result = await refresh()

    assert result["success"] is False
    assert result["refreshing"] is True
    assert "en cours" in result["error"]


async def test_le_refresh_signale_quand_aucun_fournisseur_ne_repond(db, engine, mode_local, monkeypatch):
    class FauxService:
        def __init__(self, session):
            self.db = session

        async def update_all_providers(self, local_mode: bool = False):
            return {"EDF": {"success": False, "error": "site injoignable"}}

    monkeypatch.setattr("src.services.price_update_service.PriceUpdateService", FauxService)
    monkeypatch.setattr(
        "src.models.database.async_session_maker",
        async_sessionmaker(engine, expire_on_commit=False),
    )

    result = await refresh()

    assert result["success"] is False
    assert result["refreshed"] == 0
    assert "site injoignable" in result["error"]


# --- Écriture locale des grilles --------------------------------------------


async def test_le_scraping_local_ne_ferme_que_la_ligne_remplacee(db, monkeypatch):
    """Le mode local ne remplace pas toutes les offres du fournisseur (règle serveur)."""
    edf = await fournisseur(db)
    remplacee = grille(edf, "Tarif Bleu Printemps 2026")
    courante = grille(edf, "Tarif Bleu Été 2026", valid_from=datetime(2026, 8, 1, tzinfo=UTC))
    autre_ligne = grille(edf, "Tempo 2026", offer_type="TEMPO")
    meme_ligne_autre_type = grille(edf, "Tarif Bleu Été 2026", offer_type="HC_HP")
    db.add_all([remplacee, courante, autre_ligne, meme_ligne_autre_type])
    await db.commit()

    FauxScraper.offres = [
        OfferData(
            name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6,
            subscription_price=12.3, base_price=0.30,
        )
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert result["success"] is True
    # Mise à jour en place de la grille courante, pas de nouvelle ligne
    assert (result["offers_created"], result["offers_updated"]) == (0, 1)
    assert await compte(db) == 4
    assert float(courante.base_price) == 0.30
    # Seule la grille de même ligne et même type absente du site est fermée
    assert remplacee.valid_to is not None
    assert remplacee.closure_reason == "superseded"
    assert remplacee.is_active is True
    assert courante.valid_to is None
    assert autre_ligne.valid_to is None
    assert meme_ligne_autre_type.valid_to is None


async def test_un_repli_ne_ferme_pas_les_autres_puissances_de_la_ligne(db, monkeypatch):
    """Lecture non concluante (repli ou lecture partielle) : rien n'est fermé (MED-165).

    Reproduit la régression Plenitude : un scraper en repli ne retourne qu'une
    puissance de la ligne ; les autres puissances ne sont pas des absences prouvées
    et ne doivent pas être fermées « remplacées ».
    """
    edf = await fournisseur(db)
    cible = grille(edf, "Pleniweb 1 an", kva=3)
    autres = [grille(edf, "Pleniweb 1 an", kva=kva) for kva in (6, 9, 12)]
    db.add_all([cible, *autres])
    await db.commit()

    FauxScraper.offres = [
        OfferData(
            name="Pleniweb 1 an", offer_type="BASE", power_kva=3,
            subscription_price=12.0, base_price=0.20,
        )
    ]
    FauxScraper.site_read = False
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)
    try:
        result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)
    finally:
        FauxScraper.site_read = True
        FauxScraper.offres = []

    assert result["success"] is True
    # Ni la puissance retournée par le repli ni les autres ne sont touchées
    for g in (cible, *autres):
        assert g.valid_to is None
        assert g.closure_reason is None
        assert g.is_active is True


async def test_le_scraping_local_remet_en_service_une_grille_reproposee(db, monkeypatch):
    edf = await fournisseur(db)
    fermee = grille(
        edf, "Tarif Bleu Printemps 2026",
        valid_to=MAINTENANT - timedelta(days=30),
        closure_reason="superseded",
    )
    db.add(fermee)
    await db.commit()

    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Printemps 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert (result["offers_created"], result["offers_updated"]) == (0, 1)
    assert await compte(db) == 1
    assert fermee.valid_to is None
    assert fermee.closure_reason is None
    assert fermee.is_active is True


async def test_une_clé_deja_ouverte_ne_reactive_pas_la_version_fermee(db, monkeypatch):
    """La grille encore ouverte reçoit la mise à jour : jamais de réactivation en doublon.

    Une grille fermée garde `is_active=True` (MED-159) : sans tri sur `valid_to`, elle est
    rééquipotentielle à l'active, reçoit les valeurs du site et se réactive à côté d'elle
    (régression OHM du 23/12 : 302 doublons actifs).
    """
    edf = await fournisseur(db)
    # La version fermée est la plus récemment mise à jour : elle gagnerait un tie-break
    # sur `updated_at` si `valid_to` n'était pas prioritaire
    fermee = grille(
        edf, "Tarif Bleu Été 2026",
        valid_to=MAINTENANT - timedelta(days=10),
        closure_reason="superseded",
        updated_at=MAINTENANT,
    )
    ouverte = grille(edf, "Tarif Bleu Été 2026", updated_at=MAINTENANT - timedelta(days=5))
    db.add_all([fermee, ouverte])
    await db.commit()

    FauxScraper.offres = [
        OfferData(
            name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6,
            subscription_price=13.0, base_price=0.30,
        )
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert (result["offers_created"], result["offers_updated"]) == (0, 1)
    assert await compte(db) == 2
    # Seule la grille ouverte est mise à jour
    assert float(ouverte.base_price) == 0.30
    assert ouverte.valid_to is None and ouverte.closure_reason is None
    # La version fermée reste fermée : pas de réactivation en doublon
    assert fermee.valid_to is not None
    assert fermee.closure_reason == "superseded"
    assert float(fermee.base_price) == 0.25


async def test_un_scraping_local_sans_offre_ne_touche_a_rien(db, monkeypatch):
    """Site injoignable sans repli : rien n'est fermé, la base reste en l'état."""
    edf = await fournisseur(db)
    ouverte = grille(edf, "Tarif Bleu Été 2026")
    db.add(ouverte)
    await db.commit()

    FauxScraper.offres = []
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert result["success"] is False
    assert ouverte.valid_to is None
    assert ouverte.is_active is True


async def test_hors_mode_local_on_remplace_toutes_les_offres(db, monkeypatch):
    """Règle serveur inchangée : toutes les offres du fournisseur sont remplacées."""
    edf = await fournisseur(db)
    remplacée = grille(edf, "Tarif Bleu Printemps 2026")
    autre = grille(edf, "Tempo 2026", offer_type="TEMPO")
    db.add_all([remplacée, autre])
    await db.commit()

    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF")

    assert result["success"] is True
    assert result["offers_created"] == 1
    assert remplacée.is_active is False and remplacée.valid_to is not None
    assert autre.is_active is False and autre.valid_to is not None


# --- Retrait automatique (MED-165, règle « absente du site ») -----------------


async def _sighting(
    db: AsyncSession,
    edf: EnergyProvider,
    line: str,
    offer_type: str = "BASE",
    miss_count: int = 0,
    first_missed_at: datetime | None = None,
    last_missed_at: datetime | None = None,
) -> None:
    """Pose (ou réinitialise) un sighting pour simuler des passages de scraping précédents."""
    await db.execute(
        text(
            "INSERT INTO offer_sightings (provider_id, offer_line, offer_type, "
            "last_seen_at, miss_count, first_missed_at, last_missed_at) "
            "VALUES (:provider_id, :line, :offer_type, :now, :miss, :first, :last) "
            "ON CONFLICT (provider_id, offer_line, offer_type) DO UPDATE SET "
            "miss_count = excluded.miss_count, first_missed_at = excluded.first_missed_at, "
            "last_missed_at = excluded.last_missed_at"
        ),
        {
            "provider_id": edf.id,
            "line": line,
            "offer_type": offer_type,
            "now": MAINTENANT,
            "miss": miss_count,
            "first": first_missed_at,
            "last": last_missed_at,
        },
    )
    await db.commit()


async def _sighting_de(db: AsyncSession, edf: EnergyProvider, line: str, offer_type: str = "BASE"):
    """Lit un sighting pour vérifier son compteur d'absence."""
    row = (
        await db.execute(
            text(
                "SELECT miss_count FROM offer_sightings WHERE provider_id = :provider_id "
                "AND offer_line = :line AND offer_type = :offer_type"
            ),
            {"provider_id": edf.id, "line": line, "offer_type": offer_type},
        )
    ).first()
    assert row is not None, f"sighting absent pour {line}"
    return row.miss_count


async def _jour_suivant(db: AsyncSession, edf: EnergyProvider, line: str, offer_type: str = "BASE") -> None:
    """Simule le passage du jour suivant : une absence déjà comptée redevient comptable."""
    await db.execute(
        text(
            "UPDATE offer_sightings SET last_missed_at = :hier "
            "WHERE provider_id = :provider_id AND offer_line = :line AND offer_type = :offer_type"
        ),
        {
            "hier": datetime.now(UTC) - timedelta(days=1),
            "provider_id": edf.id,
            "line": line,
            "offer_type": offer_type,
        },
    )
    await db.commit()


async def test_une_ligne_absente_trois_fois_est_fermee_comme_retiree(db, monkeypatch):
    """Ligne vue sur le site puis absente 3 jours consécutifs : fermée « retirées du site »."""
    edf = await fournisseur(db)
    presente = grille(edf, "Tarif Bleu Été 2026")
    absente = grille(edf, "Zen Fixe")
    db.add_all([presente, absente])
    await db.commit()
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    tarif_bleu = OfferData(
        name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0
    )
    zen_fixe = OfferData(name="Zen Fixe", offer_type="BASE", power_kva=6, subscription_price=12.0)

    # Jour 1 : les deux lignes sont vendues sur le site — rien n'est fermé
    FauxScraper.offres = [tarif_bleu, zen_fixe]
    premier = await PriceUpdateService(db).update_provider("EDF", local_mode=True)
    assert premier["success"] is True and premier["offers_closed"] == 0
    assert absente.valid_to is None
    assert (await _sighting_de(db, edf, "zen fixe")) == 0

    # Jours 2 à 4 : Zen Fixe n'est plus sur le site
    FauxScraper.offres = [tarif_bleu]
    for _ in range(3):
        dernier = await PriceUpdateService(db).update_provider("EDF", local_mode=True)
        assert dernier["success"] is True
        await _jour_suivant(db, edf, "zen fixe")

    # 3 absences consécutives : la ligne est fermée, la ligne restante est intacte
    assert dernier["offers_closed"] == 1
    assert absente.valid_to is not None
    assert absente.closure_reason == "withdrawn"
    assert absente.is_active is False
    assert presente.valid_to is None and presente.is_active is True
    assert (await _sighting_de(db, edf, "zen fixe")) == 3


async def test_une_ligne_jamais_vue_par_le_scraper_n_est_pas_fermee(db, monkeypatch):
    """Contribution utilisateur ou ligne étrangère au scraper : jamais fermée par la règle."""
    edf = await fournisseur(db)
    contribution = grille(edf, "Mon offre perso")
    tarif_bleu = grille(edf, "Tarif Bleu Été 2026")
    db.add_all([contribution, tarif_bleu])
    await db.commit()

    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    for _ in range(3):
        result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert result["success"] is True and result["offers_closed"] == 0
    assert contribution.valid_to is None and contribution.is_active is True


async def test_un_scraping_partiel_ne_compte_pas_les_absences(db, monkeypatch):
    """Lecture partielle du site (`site_read` faux) : une absence ne prouve rien."""
    edf = await fournisseur(db)
    absente = grille(edf, "Zen Fixe")
    db.add(absente)
    await db.commit()
    await _sighting(db, edf, "zen fixe")

    # Le scraper renvoie bien des offres (lecture partielle), mais sans Zen Fixe
    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    FauxScraper.site_read = False
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)
    try:
        for _ in range(3):
            result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)
            await _jour_suivant(db, edf, "zen fixe")

        assert result["success"] is True and result["offers_closed"] == 0
        assert (await _sighting_de(db, edf, "zen fixe")) == 0
        assert absente.valid_to is None and absente.is_active is True
    finally:
        FauxScraper.site_read = True
        FauxScraper.offres = []


async def test_une_ligne_illisible_ne_compte_pas_son_absence(db, monkeypatch):
    """Grille publiée mais non lisible ce passage : on ne conclut ni en présence ni en absence."""
    edf = await fournisseur(db)
    illisible = grille(edf, "Ohm Saisons", offer_type="SEASONAL")
    lisible = grille(edf, "Tarif Bleu Été 2026")
    db.add_all([illisible, lisible])
    await db.commit()
    await _sighting(db, edf, "ohm saisons", offer_type="SEASONAL", miss_count=2)

    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    FauxScraper.unreadable_lines = {("Ohm Saisons", "SEASONAL")}
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)
    try:
        for _ in range(3):
            result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)
            await _jour_suivant(db, edf, "ohm saisons", offer_type="SEASONAL")

        # Le compteur d'absence reste à 2 : une grille qu'on ne sait pas lire n'est pas retirée
        assert result["success"] is True and result["offers_closed"] == 0
        assert (await _sighting_de(db, edf, "ohm saisons", offer_type="SEASONAL")) == 2
        assert illisible.valid_to is None and illisible.is_active is True
        assert lisible.valid_to is None and lisible.is_active is True
    finally:
        FauxScraper.unreadable_lines = set()
        FauxScraper.offres = []


async def test_une_ligne_reproposee_est_reouverte(db, monkeypatch):
    """Une ligne fermée pour retrait réapparaît sur le site : elle redevient courante."""
    edf = await fournisseur(db)
    fermee = grille(
        edf,
        "Zen Fixe",
        valid_to=MAINTENANT - timedelta(days=2),
        closure_reason="withdrawn",
        is_active=False,
    )
    db.add(fermee)
    await db.commit()
    await _sighting(
        db, edf, "zen fixe",
        miss_count=3,
        first_missed_at=MAINTENANT - timedelta(days=3),
        last_missed_at=MAINTENANT - timedelta(days=1),
    )

    FauxScraper.offres = [
        OfferData(name="Zen Fixe", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)

    result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

    assert result["success"] is True and result["offers_closed"] == 0
    assert fermee.valid_to is None
    assert fermee.closure_reason is None
    assert fermee.is_active is True
    # Le compteur d'absence repart à zéro
    assert (await _sighting_de(db, edf, "zen fixe")) == 0


async def test_une_absence_ne_compte_qu_une_fois_par_jour(db, monkeypatch):
    """Un rafraîchissement manuel répété le même jour ne cumule pas les absences."""
    edf = await fournisseur(db)
    absente = grille(edf, "Zen Fixe")
    db.add(absente)
    await db.commit()
    # Absence déjà comptée aujourd'hui : 2 absences sur les 3 requises
    await _sighting(
        db, edf, "zen fixe", miss_count=2, last_missed_at=datetime.now(UTC)
    )

    FauxScraper.offres = [
        OfferData(name="Tarif Bleu Été 2026", offer_type="BASE", power_kva=6, subscription_price=12.0)
    ]
    monkeypatch.setitem(PriceUpdateService.SCRAPERS, "EDF", FauxScraper)
    try:
        for _ in range(3):
            result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

        # Le compteur n'a pas bougé et la ligne est toujours ouverte
        assert result["success"] is True and result["offers_closed"] == 0
        assert (await _sighting_de(db, edf, "zen fixe")) == 2
        assert absente.valid_to is None and absente.is_active is True

        # Le jour suivant, l'absence compte à nouveau et atteint le seuil
        await _jour_suivant(db, edf, "zen fixe")
        result = await PriceUpdateService(db).update_provider("EDF", local_mode=True)

        assert result["offers_closed"] == 1
        assert absente.closure_reason == "withdrawn"
        assert (await _sighting_de(db, edf, "zen fixe")) == 3
    finally:
        FauxScraper.offres = []


async def test_les_offres_en_cache_ne_creent_pas_de_sighting(db, monkeypatch):
    """Le chemin « offres en cache » ne lit pas le site : aucune vue n'est enregistrée."""
    edf = await fournisseur(db)
    db.add(grille(edf, "Tarif Bleu Été 2026"))
    await db.commit()

    result = await PriceUpdateService(db).update_provider(
        "EDF",
        local_mode=True,
        cached_offers=[
            {
                "name": "Zen Fixe",
                "offer_type": "BASE",
                "power_kva": 6,
                "subscription_price": 12.0,
            }
        ],
    )

    assert result["success"] is True
    # Jamais vu sur le site (cache seulement) : aucun sighting, donc aucune fermeture possible
    rows = (
        await db.execute(
            text("SELECT offer_line FROM offer_sightings WHERE provider_id = :provider_id"),
            {"provider_id": edf.id},
        )
    ).all()
    assert rows == []


# --- API du catalogue --------------------------------------------------------


async def test_les_compteurs_du_catalogue(db):
    edf = await fournisseur(db)
    db.add_all([
        grille(edf, "Tarif Bleu Été 2026"),
        grille(edf, "Tempo 2026", offer_type="TEMPO"),
        grille(edf, "Tarif Bleu Printemps 2026", valid_to=MAINTENANT - timedelta(days=10), closure_reason="superseded"),
        grille(edf, "Energie Vertemps", is_active=False),
    ])
    await db.commit()

    data = (await offers_stats(db=db)).data

    assert data == {
        "total": 4,
        "active": 2,
        "closed_auto": 1,
        "closed_by_reason": {"superseded": 1},
    }


async def test_le_statut_de_l_api_reflete_le_mode(mode_local):
    data = (await offers_local_status()).data
    assert data["enabled"] is True
    assert data["refreshing"] is False
    assert data["providers"] == []


async def test_le_refresh_de_l_api_repond_404_sans_le_drapeau():
    with pytest.raises(HTTPException) as excinfo:
        await offers_local_refresh(provider=None, current_user=USER)
    assert excinfo.value.status_code == 404


async def test_le_refresh_de_l_api_declenche_le_passage(mode_local, monkeypatch):
    passage = AsyncMock(return_value={"success": True, "refreshed": 3})
    monkeypatch.setattr("src.services.local_offers.refresh", passage)

    response = await offers_local_refresh(provider="EDF", current_user=USER)

    passage.assert_awaited_once_with("EDF")
    assert response.success is True
    assert response.data == {"success": True, "refreshed": 3}


async def test_le_refresh_de_l_api_signale_un_echec(mode_local, monkeypatch):
    monkeypatch.setattr(
        "src.services.local_offers.refresh",
        AsyncMock(return_value={"success": False, "error": "Aucun fournisseur rafraîchi"}),
    )

    response = await offers_local_refresh(provider=None, current_user=USER)

    assert response.success is False
    assert response.error is not None
    assert response.error.code == "LOCAL_REFRESH_FAILED"


# --- Planificateur -----------------------------------------------------------


def _jobs(monkeypatch) -> dict:
    monkeypatch.setattr(settings, "SERVER_MODE", False)
    monkeypatch.setattr(AsyncIOScheduler, "start", lambda self, *args, **kwargs: None)
    planificateur = SyncScheduler()
    planificateur.start()
    return {job.id: job for job in planificateur._scheduler.get_jobs()}


def test_le_cron_local_ne_se_declenche_qu_avec_le_drapeau(monkeypatch):
    sans_drapeau = _jobs(monkeypatch)
    assert "refresh_local_offers" not in sans_drapeau
    assert "refresh_local_offers_startup" not in sans_drapeau

    monkeypatch.setattr(settings, "LOCAL_OFFERS_ENABLED", True)
    jobs = _jobs(monkeypatch)

    cron = jobs["refresh_local_offers"]
    assert isinstance(cron.trigger, CronTrigger)
    assert cron.trigger.jitter and cron.trigger.jitter == GATEWAY_JITTER_SECONDS
    assert "refresh_local_offers_startup" in jobs
