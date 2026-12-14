"""Grilles périmées : ligne de produit, périodes déclarées et clôture (MED-159)."""
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.models import EnergyOffer, EnergyProvider, User
from src.models.base import Base
from src.routers import energy_offers
from src.services.offer_cleanup import (
    STALE_PRICE_DAYS,
    close_superseded_offers,
    declared_period_end,
)
from src.services.offer_names import offer_line

MAINTENANT = datetime(2026, 12, 13, 12, tzinfo=UTC)
PRIX_FRAIS = MAINTENANT - timedelta(days=7)
PRIX_VIEUX = MAINTENANT - timedelta(days=STALE_PRICE_DAYS + 10)


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    tables = [User.__table__, EnergyProvider.__table__, EnergyOffer.__table__]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def gaz(db: AsyncSession) -> EnergyProvider:
    fournisseur = EnergyProvider(name="Gaz de bordeaux")
    db.add(fournisseur)
    await db.commit()
    return fournisseur


def grille(
    fournisseur: EnergyProvider,
    nom: str,
    debut: datetime,
    *,
    prix: datetime | None = None,
    offre_type: str = "BASE",
    kva: int | None = 6,
    **kwargs,
) -> EnergyOffer:
    return EnergyOffer(
        provider_id=fournisseur.id, name=nom, offer_type=offre_type, power_kva=kva,
        subscription_price=10.0, base_price=0.25,
        valid_from=debut, price_updated_at=prix if prix is not None else PRIX_VIEUX,
        **kwargs,
    )


async def ouvertes(db: AsyncSession) -> list[EnergyOffer]:
    resultat = await db.execute(select(EnergyOffer).where(EnergyOffer.valid_to.is_(None)))
    return list(resultat.scalars().all())


async def toutes(db: AsyncSession) -> list[EnergyOffer]:
    resultat = await db.execute(select(EnergyOffer))
    return list(resultat.scalars().all())


# --- Ligne de produit -------------------------------------------------------


@pytest.mark.parametrize("nom,attendu", [
    ("Ecodigo Elec Juillet 2026", "ecodigo elec"),
    ("Ecodigo Elec Septembre 2026", "ecodigo elec"),
    ("Ecodigo Elec (automne 2026)", "ecodigo elec"),
    ("Ecodigo BASE automne 2026", "ecodigo base"),
    ("Ecodigo Été 2026 Fixe", "ecodigo fixe"),
    ("Sérénité Fixe 1 an", "serenite fixe 1 an"),
    ("Sérénité Fixe 2 ans", "serenite fixe 2 ans"),
    ("Tarif Bleu", "tarif bleu"),
    ("Octopus UFC 2025", "octopus ufc"),
    (None, ""),
    ("2026", ""),
])
def test_ligne_de_produit_sans_jetons_dates(nom, attendu):
    """Les mois, saisons et années tombent ; les produits distincts restent distincts."""
    assert offer_line(nom) == attendu


@pytest.mark.parametrize("nom,attendu", [
    ("Ecodegen Elec Fixe", None),
    ("Sérénité Fixe 1 an", None),
    ("Tarif Bleu", None),
    (None, None),
])
def test_periode_absente(nom, attendu):
    """Sans année (20xx) dans le nom, il n'y a pas de période à déclarer."""
    assert declared_period_end(nom) == attendu


@pytest.mark.parametrize("nom,attendu", [
    # Mois → dernier jour du mois déclaré
    ("Ecodigo Elec Juillet 2026", "2026-07-31"),
    ("Ecodegen Mars 2025", "2025-03-31"),
    # Saison → dernier mois inclus
    ("Ecodegen Printemps 2026", "2026-05-31"),
    ("Ecodegen Ete 2026", "2026-08-31"),
    ("Ecodegen (automne 2026)", "2026-11-30"),
    # Hiver civil : décembre → février de l'année suivante
    ("Ecodegen Hiver 2026", "2027-02-28"),
    # Année seule
    ("Octopus UFC 2025", "2025-12-31"),
    ("Ecodegen Elec 2026", "2026-12-31"),
])
def test_periode_finie_dans_le_nom(nom, attendu):
    from datetime import date

    assert declared_period_end(nom) == date.fromisoformat(attendu)


# --- Règle A : successeur ---------------------------------------------------


@pytest.mark.asyncio
async def test_successeur_meme_ligne_cloture_l_ancienne_grille(db, gaz):
    """« Juillet 2026 » cède la place à « Septembre 2026 » malgré le renommage."""
    ancienne = grille(gaz, "Ecodigo Elec Juillet 2026", datetime(2026, 6, 30, tzinfo=UTC))
    # Grille courante entretenue (prix récents) : seule l'ancienne cède la place
    successeur = grille(
        gaz, "Ecodigo Elec Septembre 2026", datetime(2026, 9, 1, tzinfo=UTC), prix=PRIX_FRAIS
    )
    db.add_all([ancienne, successeur])
    await db.commit()

    counts = await close_superseded_offers(db, now=MAINTENANT)
    await db.commit()

    assert counts == {"superseded": 1, "period": 0}
    fermees = [o for o in await toutes(db) if o.valid_to is not None]
    assert [o.id for o in fermees] == [ancienne.id]
    # Fin à la dernière seconde de la veille (jour de Paris) : aucune coupure
    assert ancienne.valid_to == energy_offers.end_of_day(
        datetime(2026, 8, 31).date()
    )
    assert successeur.valid_to is None
    # La clôture ne touche jamais is_active (réécrit par la synchro miroir)
    assert ancienne.is_active is True


@pytest.mark.asyncio
async def test_produits_distincts_ne_se_remplacent_pas(db, gaz):
    """« Fixe 1 an » et « Fixe 2 ans » ne partagent aucun jeton daté : ouverts ensemble."""
    db.add_all([
        grille(gaz, "Sérénité Fixe 1 an", datetime(2026, 1, 1, tzinfo=UTC)),
        grille(gaz, "Sérénité Fixe 2 ans", datetime(2026, 1, 1, tzinfo=UTC)),
    ])
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts == {"superseded": 0, "period": 0}
    assert len(await ouvertes(db)) == 2


@pytest.mark.asyncio
async def test_puissances_soeurs_non_cloturees(db, gaz):
    """La règle A groupe aussi par puissance : 6 kVA ne remplace pas 9 kVA."""
    db.add_all([
        grille(gaz, "Ecodegen 2026", datetime(2025, 1, 1, tzinfo=UTC), kva=6),
        grille(gaz, "Ecodegen", datetime(2026, 6, 1, tzinfo=UTC), kva=9),
    ])
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts["superseded"] == 0
    assert len(await ouvertes(db)) == 2


@pytest.mark.asyncio
async def test_successeur_meme_jour_ne_cloture_rien(db, gaz):
    """Deux grilles de la même journée : ni l'une ni l'autre n'est prédécesseur."""
    db.add_all([
        grille(gaz, "Ecodegen 2026", datetime(2026, 7, 1, 12, tzinfo=UTC)),
        grille(gaz, "Ecodegen 2026", datetime(2026, 7, 1, 20, tzinfo=UTC)),
    ])
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts["superseded"] == 0
    assert len(await ouvertes(db)) == 2


# --- Règle B : période finie ------------------------------------------------


@pytest.mark.asyncio
async def test_periode_finie_et_prix_vieux_clotent_en_fin_de_periode(db, gaz):
    """« Printemps 2026 » non rafraîchi depuis plus de 90 jours est close au 31/05."""
    offre = grille(gaz, "Ecodegen Elec Printemps 2026 Fixe", datetime(2026, 3, 9, tzinfo=UTC))
    db.add(offre)
    await db.commit()

    counts = await close_superseded_offers(db, now=MAINTENANT)
    await db.commit()

    assert counts == {"superseded": 0, "period": 1}
    assert offre.valid_to == energy_offers.end_of_day(datetime(2026, 5, 31).date())


@pytest.mark.asyncio
async def test_grille_rafraichie_restee_ouverte(db, gaz):
    """Prix mis à jour depuis moins de 90 jours : le nom ne prouve pas l'abandon."""
    offre = grille(
        gaz, "Ecodegen BASE (automne 2026)",
        datetime(2026, 11, 23, tzinfo=UTC), prix=PRIX_FRAIS,
    )
    db.add(offre)
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts["period"] == 0
    assert offre.valid_to is None


@pytest.mark.asyncio
async def test_nom_dated_mais_grille_publiee_apres_non_concluant(db, gaz):
    """« UFC 2025 » publié en février 2026 : le nom ne décrit pas sa validité."""
    offre = grille(gaz, "Octopus UFC 2025", datetime(2026, 2, 1, tzinfo=UTC))
    db.add(offre)
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts["period"] == 0
    assert offre.valid_to is None


@pytest.mark.asyncio
async def test_periode_encore_en_cours(db, gaz):
    offre = grille(gaz, "Ecodegen Hiver 2026", datetime(2026, 11, 1, tzinfo=UTC))
    db.add(offre)
    await db.commit()
    counts = await close_superseded_offers(db, now=MAINTENANT)
    assert counts == {"superseded": 0, "period": 0}
    assert offre.valid_to is None


@pytest.mark.asyncio
async def test_nettoyage_idempotent(db, gaz):
    """Deuxième exécution : tout est déjà close, rien n'est retouché."""
    db.add_all([
        grille(gaz, "Ecodegen Juillet 2026", datetime(2026, 6, 30, tzinfo=UTC)),
        grille(gaz, "Ecodegen 2026", datetime(2026, 9, 1, tzinfo=UTC)),
    ])
    await db.commit()
    premier = await close_superseded_offers(db, now=MAINTENANT)
    await db.commit()
    second = await close_superseded_offers(db, now=MAINTENANT)
    assert sum(premier.values()) == 1
    assert second == {"superseded": 0, "period": 0}


# --- Règle de clôture des contributions -------------------------------------


@pytest.mark.asyncio
async def test_successeur_renomme_cloture_le_predesseur(db, gaz):
    """deactivate_previous_offers rapproche aussi par ligne de produit (MED-159)."""
    ancienne = grille(gaz, "Ecodegen Elec Juillet 2026", datetime(2026, 6, 30, tzinfo=UTC))
    autre = grille(gaz, "Tarif Bleu", datetime(2025, 1, 1, tzinfo=UTC))
    db.add_all([ancienne, autre])
    await db.commit()

    nombre = await energy_offers.deactivate_previous_offers(
        db, gaz.id, "BASE", "Ecodegen Elec Septembre 2026", 6, datetime(2026, 9, 1, tzinfo=UTC)
    )
    await db.commit()

    assert nombre == 1
    assert ancienne.valid_to == energy_offers.end_of_day(datetime(2026, 8, 31).date())
    assert autre.valid_to is None


# --- Motif de clôture (MED-165) ----------------------------------------------


@pytest.mark.asyncio
async def test_chaque_regle_de_cloture_pose_son_motif(db, gaz):
    """closure_reason alimente le compteur du catalogue : chaque règle renseigne la sienne."""
    ancienne = grille(gaz, "Ecodigo Elec Juillet 2026", datetime(2026, 6, 30, tzinfo=UTC))
    successeur = grille(
        gaz, "Ecodigo Elec Septembre 2026", datetime(2026, 9, 1, tzinfo=UTC), prix=PRIX_FRAIS
    )
    perimee = grille(gaz, "Ecodegen Elec Printemps 2026 Fixe", datetime(2026, 3, 9, tzinfo=UTC))
    intacte = grille(gaz, "Sérénité Fixe 1 an", datetime(2026, 1, 1, tzinfo=UTC))
    db.add_all([ancienne, successeur, perimee, intacte])
    await db.commit()

    counts = await close_superseded_offers(db, now=MAINTENANT)
    await db.commit()

    assert counts == {"superseded": 1, "period": 1}
    assert ancienne.closure_reason == "superseded"
    assert perimee.closure_reason == "period"
    assert successeur.closure_reason is None
    assert intacte.closure_reason is None


@pytest.mark.asyncio
async def test_le_nettoyage_ne_reouvre_jamais_une_grille_close(db, gaz):
    """Une grille close garde son motif : le nettoyage ne s'applique qu'aux grilles ouvertes."""
    fermee = grille(
        gaz, "Ecodegen Elec Printemps 2026 Fixe",
        datetime(2026, 3, 9, tzinfo=UTC),
        valid_to=datetime(2026, 5, 31, 23, 59, tzinfo=UTC),
        closure_reason="period",
    )
    db.add(fermee)
    await db.commit()

    counts = await close_superseded_offers(db, now=MAINTENANT)

    assert counts == {"superseded": 0, "period": 0}
    assert fermee.closure_reason == "period"
