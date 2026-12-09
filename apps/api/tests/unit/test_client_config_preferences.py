"""Réglages de connexion MyElectricalData éditables depuis l'écran Préférences.

Vérifie que les valeurs enregistrées remplacent les options de l'add-on, que le
secret n'est jamais renvoyé en clair et que les réglages s'appliquent à chaud.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.adapters.myelectricaldata import get_med_adapter
from src.config import settings
from src.models import Base
from src.models.database import get_db
from src.routers import client_config


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        yield db
    await engine.dispose()


@pytest.fixture
def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(client_config.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: session
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture(autouse=True)
def options_addon(monkeypatch: pytest.MonkeyPatch) -> None:
    """Options de l'add-on : valeurs de repli tant que rien n'est enregistré."""
    monkeypatch.setattr(settings, "MED_API_URL", "https://passerelle.test/api")
    monkeypatch.setattr(settings, "MED_CLIENT_ID", "cli_options")
    monkeypatch.setattr(settings, "MED_CLIENT_SECRET", "secret_options")
    # L'adaptateur est un singleton : repartir des options à chaque test.
    adapter = get_med_adapter()
    monkeypatch.setattr(adapter, "base_url", "https://passerelle.test/api")
    monkeypatch.setattr(adapter, "client_id", "cli_options")
    monkeypatch.setattr(adapter, "client_secret", "secret_options")


async def test_lecture_par_defaut_depuis_les_options(client: httpx.AsyncClient) -> None:
    reponse = await client.get("/api/client-config")
    assert reponse.status_code == 200
    data = reponse.json()["data"]
    assert data == {
        "api_url": "https://passerelle.test/api",
        "client_id": "cli_options",
        "client_secret_set": True,
        "overridden": False,
    }
    assert "secret_options" not in reponse.text


async def test_enregistrement_applique_a_chaud(client: httpx.AsyncClient) -> None:
    reponse = await client.put(
        "/api/client-config",
        json={
            "api_url": " https://ma-passerelle.test/api/ ",
            "client_id": " cli_pref ",
            "client_secret": "secret_pref",
        },
    )
    assert reponse.status_code == 200
    data = reponse.json()["data"]
    assert data["api_url"] == "https://ma-passerelle.test/api"
    assert data["client_id"] == "cli_pref"
    assert data["client_secret_set"] is True
    assert data["overridden"] is True
    assert "secret_pref" not in reponse.text

    adapter = get_med_adapter()
    assert adapter.base_url == "https://ma-passerelle.test/api"
    assert adapter.client_id == "cli_pref"
    assert adapter.client_secret == "secret_pref"


async def test_secret_vide_conserve_le_secret_existant(client: httpx.AsyncClient) -> None:
    await client.put(
        "/api/client-config",
        json={"api_url": "https://passerelle.test/api", "client_id": "cli_pref", "client_secret": "secret_pref"},
    )
    reponse = await client.put(
        "/api/client-config",
        json={"api_url": "https://autre.test/api", "client_id": "cli_pref"},
    )
    assert reponse.status_code == 200
    assert get_med_adapter().client_secret == "secret_pref"
    assert get_med_adapter().base_url == "https://autre.test/api"


async def test_url_invalide_refusee(client: httpx.AsyncClient) -> None:
    reponse = await client.put(
        "/api/client-config",
        json={"api_url": "pas-une-url", "client_id": "cli_pref"},
    )
    assert reponse.status_code == 400
    assert get_med_adapter().base_url == "https://passerelle.test/api"
