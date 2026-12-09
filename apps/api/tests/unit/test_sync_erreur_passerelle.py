"""Passerelle en erreur (503) pendant une synchro : la base ne doit pas planter (issue amont #229)

Après le rollback d'une requête en erreur, la synchro relisait sync_status, expiré par le rollback :
chargement implicite interdit en asynchrone (« greenlet_spawn has not been called »), puis
« This Session's transaction has been rolled back » sur tous les types suivants du PDL.
"""

from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.myelectricaldata import GatewayHTTPError
from src.models.client_mode import DataGranularity, SyncStatusType
from tests.unit.test_sync_courbe_no_data import PRM, add_curve, db, make_service  # noqa: F401


def erreur_503() -> GatewayHTTPError:
    request = httpx.Request("GET", "https://passerelle.example/api/enedis/consumption/detail")
    response = httpx.Response(503, request=request)
    return GatewayHTTPError("Passerelle MyElectricalData indisponible (HTTP 503)", request=request, response=response)


async def test_passerelle_503_courbe_statut_enregistre(db: AsyncSession) -> None:  # noqa: F811
    today = date.today()
    await add_curve(db, today - timedelta(days=30), today - timedelta(days=4))
    service = make_service(db)
    service.adapter.get_consumption_detail.side_effect = erreur_503()

    # Contrat amont MED-153 : le statut est enregistré puis l'erreur est relevée pour sync_all
    with pytest.raises(GatewayHTTPError):
        await service._sync_consumption_detail(PRM)

    status = await service._get_or_create_sync_status(PRM, "consumption", DataGranularity.DETAILED)
    assert status.status == SyncStatusType.FAILED
    assert "indisponible" in (status.error_message or "")
    assert status.error_count >= 1


ENEDIS_429 = {
    "success": False,
    "error": {
        "code": "ENEDIS_ERROR",
        "message": "Failed to fetch 2023-11-29 to 2024-11-28: Client error '429 Too Many Requests' for url "
        "'https://gw.ext.prod.api.enedis.fr/mesure_synchrone_auto/v2/consommation_quotidienne?pointId=X'",
        "field": None,
    },
}


async def test_passerelle_503_une_seule_requete(db: AsyncSession) -> None:  # noqa: F811
    """Passerelle indisponible : arrêt à la première plage au lieu d'une centaine en rafale"""
    service = make_service(db)
    service.adapter.get_consumption_detail.side_effect = erreur_503()

    # aucune courbe : ~104 semaines manquantes ; une seule appelée avant l'arrêt (MED-153)
    with pytest.raises(GatewayHTTPError):
        await service._sync_consumption_detail(PRM)

    assert service.adapter.get_consumption_detail.call_count == 1


async def test_enedis_429_arrete_la_synchro_du_type(db: AsyncSession) -> None:  # noqa: F811
    service = make_service(db)
    service.adapter.get_consumption_detail.return_value = ENEDIS_429

    await service._sync_consumption_detail(PRM)

    assert service.adapter.get_consumption_detail.call_count == 1
    status = await service._get_or_create_sync_status(PRM, "consumption", DataGranularity.DETAILED)
    assert status.status == SyncStatusType.PARTIAL
    assert "HTTP 429" in status.error_message
