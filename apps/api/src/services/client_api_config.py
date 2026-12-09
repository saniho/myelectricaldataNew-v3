"""Réglages de connexion à la passerelle MyElectricalData (mode client).

Les valeurs par défaut viennent des options de l'add-on (variables d'environnement).
L'écran Préférences peut les remplacer ; le remplacement est stocké en base et
appliqué à chaud à l'adaptateur, sans redémarrage du conteneur.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from ..adapters.myelectricaldata import get_med_adapter
from ..config import settings
from ..models.client_mode import ClientApiConfig

logger = logging.getLogger(__name__)

CONFIG_ID = 1


def normalize_api_url(value: str) -> str:
    """Valider et normaliser l'URL de la passerelle (sans barre oblique finale)."""
    url = value.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("L'URL de l'API doit commencer par http:// ou https://")
    return url


def effective_config(saved: ClientApiConfig | None) -> tuple[str, str, str]:
    """Valeurs réellement utilisées : la base l'emporte, sinon les options de l'add-on."""
    api_url = (saved.api_url if saved and saved.api_url else settings.MED_API_URL).rstrip("/")
    client_id = saved.client_id if saved and saved.client_id else settings.MED_CLIENT_ID
    client_secret = saved.client_secret if saved and saved.client_secret else settings.MED_CLIENT_SECRET
    return api_url, client_id, client_secret


def apply_runtime_config(saved: ClientApiConfig | None) -> None:
    """Appliquer les réglages à l'adaptateur déjà instancié (sans redémarrage)."""
    api_url, client_id, client_secret = effective_config(saved)
    adapter = get_med_adapter()
    adapter.base_url = api_url
    adapter.client_id = client_id
    adapter.client_secret = client_secret


async def get_saved_config(db: AsyncSession) -> ClientApiConfig | None:
    return await db.get(ClientApiConfig, CONFIG_ID)


async def load_saved_config(db: AsyncSession) -> None:
    """Charger les réglages enregistrés au démarrage et les appliquer."""
    saved = await get_saved_config(db)
    apply_runtime_config(saved)
    if saved:
        logger.info("[MED] Réglages de connexion chargés depuis la base")


async def save_config(
    db: AsyncSession,
    *,
    api_url: str,
    client_id: str,
    client_secret: str | None,
) -> ClientApiConfig:
    """Enregistrer les réglages et les appliquer immédiatement.

    client_secret vide ou None : conserver le secret déjà enregistré (ou
    celui des options de l'add-on), pour ne pas l'effacer à chaque sauvegarde.
    """
    url = normalize_api_url(api_url)
    identifiant = client_id.strip()
    if not identifiant:
        raise ValueError("Le client_id est requis")

    saved = await get_saved_config(db)
    if saved is None:
        saved = ClientApiConfig(id=CONFIG_ID)
        db.add(saved)
    saved.api_url = url
    saved.client_id = identifiant
    if client_secret:
        saved.client_secret = client_secret
    await db.commit()
    await db.refresh(saved)
    apply_runtime_config(saved)
    return saved
