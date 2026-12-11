"""Réinjection ponctuelle MQTT : republie les valeurs stockées en base

L'écran MQTT doit pouvoir renvoyer sur le broker une période choisie (PDL,
granularité, dates) sans déclencher d'export planifié. Base SQLite en mémoire
et client MQTT factice pour vérifier le topic et le payload publiés.
"""

import json
from collections.abc import AsyncIterator
from datetime import date
from typing import Self

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.client_mode import ConsumptionData, DataGranularity, ProductionData
from src.services.exporters.mqtt import MQTTExporter

PDL = "09764109908394"
AUTRE_PDL = "50063601335079"


class FakeClient:
    """Client MQTT factice : mémorise les publications au lieu de se connecter"""

    def __init__(self) -> None:
        self.published: list[tuple[str, str, int, bool]] = []

    async def publish(
        self,
        topic: str,
        payload: str | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> None:
        self.published.append((topic, payload or "", qos, retain))

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False


def make_exporter(client: FakeClient) -> MQTTExporter:
    exporter = MQTTExporter.__new__(MQTTExporter)
    exporter.config = {
        "broker": "mqtt.local",
        "topic_prefix": "maison",
        "qos": 1,
        "retain": True,
    }
    exporter._validate_config()

    async def _fake_client() -> FakeClient:
        return client

    exporter._get_mqtt_client = _fake_client  # type: ignore[method-assign]
    return exporter


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync,
                tables=[ConsumptionData.__table__, ProductionData.__table__],
            )
        )
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


def consumption(day: date, value: int, interval: str | None = None, pdl: str = PDL) -> ConsumptionData:
    return ConsumptionData(
        usage_point_id=pdl,
        date=day,
        granularity=DataGranularity.DETAILED if interval else DataGranularity.DAILY,
        interval_start=interval,
        value=value,
    )


async def test_reinject_publie_les_valeurs_de_la_periode(db: AsyncSession) -> None:
    db.add_all([
        consumption(date(2026, 12, 1), 1200),
        consumption(date(2026, 12, 2), 1300),
        consumption(date(2026, 12, 3), 1400),
        consumption(date(2026, 11, 30), 999),  # hors période
        consumption(date(2026, 12, 2), 500, pdl=AUTRE_PDL),  # autre PDL
    ])
    await db.commit()

    client = FakeClient()
    result = await make_exporter(client).reinject_values(
        db,
        usage_point_id=PDL,
        granularity="daily",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 3),
    )

    assert result["success"] is True
    assert result["published"] == 3
    assert result["topic"] == f"maison/{PDL}/consumption/daily"
    json.dumps(result)  # réponse sérialisable

    assert len(client.published) == 1
    topic, payload, qos, retain = client.published[0]
    assert topic == f"maison/{PDL}/consumption/daily"
    assert (qos, retain) == (1, True)

    message = json.loads(payload)
    assert message["records"] == 3
    assert message["granularity"] == "daily"
    assert message["start_date"] == "2026-12-01"
    assert message["end_date"] == "2026-12-03"
    assert message["data"] == [
        {"date": "2026-12-01", "value": 1200},
        {"date": "2026-12-02", "value": 1300},
        {"date": "2026-12-03", "value": 1400},
    ]


async def test_reinject_detaille_utilise_interval_start(db: AsyncSession) -> None:
    db.add_all([
        consumption(date(2026, 12, 1), 100, interval="00:00"),
        consumption(date(2026, 12, 1), 200, interval="00:30"),
        consumption(date(2026, 12, 1), 1500),  # ligne quotidienne : même date, autre granularité
    ])
    await db.commit()

    client = FakeClient()
    result = await make_exporter(client).reinject_values(
        db,
        usage_point_id=PDL,
        granularity="detailed",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 1),
    )

    assert result["published"] == 2
    assert result["topic"] == f"maison/{PDL}/consumption/detailed"
    message = json.loads(client.published[0][1])
    assert message["data"] == [
        {"date": "2026-12-01T00:00:00", "value": 100},
        {"date": "2026-12-01T00:30:00", "value": 200},
    ]


async def test_reinject_production_sur_son_propre_topic(db: AsyncSession) -> None:
    db.add(ProductionData(
        usage_point_id=PDL,
        date=date(2026, 12, 2),
        granularity=DataGranularity.DAILY,
        value=4200,
    ))
    await db.commit()

    client = FakeClient()
    result = await make_exporter(client).reinject_values(
        db,
        usage_point_id=PDL,
        granularity="daily",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 3),
        data_type="production",
    )

    assert result["published"] == 1
    assert result["topic"] == f"maison/{PDL}/production/daily"
    assert json.loads(client.published[0][1])["data"] == [{"date": "2026-12-02", "value": 4200}]


async def test_reinject_sans_valeur_ne_publie_rien(db: AsyncSession) -> None:
    client = FakeClient()
    result = await make_exporter(client).reinject_values(
        db,
        usage_point_id=PDL,
        granularity="daily",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 3),
    )

    assert result["published"] == 0
    assert result["success"] is True
    assert "Aucune valeur" in result["message"]
    assert client.published == []


async def test_reinject_refuse_periode_et_parametres_invalides(db: AsyncSession) -> None:
    exporter = make_exporter(FakeClient())

    with pytest.raises(ValueError, match="postérieure"):
        await exporter.reinject_values(
            db,
            usage_point_id=PDL,
            granularity="daily",
            start_date=date(2026, 12, 3),
            end_date=date(2026, 12, 1),
        )

    with pytest.raises(ValueError, match="Granularité"):
        await exporter.reinject_values(
            db,
            usage_point_id=PDL,
            granularity="monthly",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 3),
        )

    with pytest.raises(ValueError, match="Type"):
        await exporter.reinject_values(
            db,
            usage_point_id=PDL,
            granularity="daily",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 3),
            data_type="tempo",
        )
