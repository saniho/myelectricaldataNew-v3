"""Réglages de connexion à la passerelle MyElectricalData (mode client).

Exposés à l'écran Préférences : URL de l'API, client_id et client_secret.
Les valeurs enregistrées remplacent les options de l'add-on et s'appliquent
à chaud, sans redémarrage du conteneur.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.client_mode import ClientApiConfig
from ..models.database import get_db
from ..services.client_api_config import effective_config, get_saved_config, save_config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/client-config", tags=["client-config"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


class ClientConfigUpdate(BaseModel):
    api_url: str = Field(min_length=1, max_length=500, description="URL de base de la passerelle")
    client_id: str = Field(min_length=1, max_length=200, description="Identifiant client MyElectricalData")
    client_secret: str | None = Field(
        default=None,
        max_length=500,
        description="Secret client ; laisser vide ou omettre pour conserver l'existant",
    )


def _payload(saved: ClientApiConfig | None) -> dict[str, Any]:
    api_url, client_id, client_secret = effective_config(saved)
    return {
        "api_url": api_url,
        "client_id": client_id,
        # Le secret n'est jamais renvoyé en clair : l'écran sait seulement s'il existe.
        "client_secret_set": bool(client_secret),
        "overridden": saved is not None,
    }


@router.get("")
async def read_client_config(db: DbSession) -> dict[str, Any]:
    """Lire les réglages de connexion effectifs."""
    saved = await get_saved_config(db)
    return {"success": True, "data": _payload(saved)}


@router.put("")
async def update_client_config(
    body: ClientConfigUpdate,
    db: DbSession,
) -> dict[str, Any]:
    """Enregistrer les réglages de connexion et les appliquer immédiatement."""
    try:
        saved_after_update = await save_config(
            db,
            api_url=body.api_url,
            client_id=body.client_id,
            client_secret=body.client_secret,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    logger.info("[MED] Réglages de connexion mis à jour depuis les préférences")
    return {"success": True, "data": _payload(saved_after_update)}
