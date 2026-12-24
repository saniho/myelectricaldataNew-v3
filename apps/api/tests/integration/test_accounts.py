"""Comptes : signup / login.

Les routeurs d'authentification (`/accounts/signup`, `/accounts/login`) ne sont montés que si
`SERVER_MODE=true` AU CHARGEMENT de `src.main`, alors que le reste de la suite tourne en mode
client (défaut). Le fichier est donc ignoré en mode client et rejoué dans un sous-processus en
mode serveur par `test_accounts_mode_serveur.py` (même relais que MED-163).

Lancement direct (même résultat) :
    SERVER_MODE=true DATABASE_URL=sqlite+aiosqlite:///<tmp>.db python -m pytest tests/integration/test_accounts.py

Le token est rendu en cookie httpOnly (`access_token`), jamais dans le corps de la réponse.
"""
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from src.config import settings
from src.main import app
from src.models.database import init_db
from src.services import email_service

pytestmark = pytest.mark.skipif(settings.CLIENT_MODE, reason="Routes du mode serveur nécessaires")

MOT_DE_PASSE = "Test123456"


@pytest.fixture(scope="module", autouse=True)
async def _base_de_test():
    """Tables créées dans la base du test (DATABASE_URL du sous-processus), emails non envoyés."""
    await init_db()
    with patch.object(email_service, "send_verification_email", AsyncMock(return_value=True)):
        yield


async def test_signup():
    """Test user signup"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.post("/accounts/signup", json={"email": "test@example.com", "password": MOT_DE_PASSE})

        assert response.status_code == 201
        data = response.json()
        assert data["success"] is True
        assert "client_id" in data["data"]
        assert "client_secret" in data["data"]


async def test_signup_duplicate_email():
    """Test signup with duplicate email"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        # First signup
        await client.post("/accounts/signup", json={"email": "duplicate@example.com", "password": MOT_DE_PASSE})

        # Second signup with same email (le routeur répond toujours 201, succès à False)
        response = await client.post(
            "/accounts/signup", json={"email": "duplicate@example.com", "password": MOT_DE_PASSE}
        )

        assert response.status_code == 201
        data = response.json()
        assert data["success"] is False
        assert data["error"]["code"] == "USER_EXISTS"


async def test_login():
    """Test user login"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        # Signup first
        await client.post("/accounts/signup", json={"email": "login@example.com", "password": MOT_DE_PASSE})

        # Login
        response = await client.post("/accounts/login", json={"email": "login@example.com", "password": MOT_DE_PASSE})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "access_token" in response.cookies


async def test_login_invalid_credentials():
    """Test login with invalid credentials"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.post(
            "/accounts/login", json={"email": "nonexistent@example.com", "password": "wrongpassword"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert data["error"]["code"] == "INVALID_CREDENTIALS"
