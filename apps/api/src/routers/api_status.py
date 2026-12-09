"""Router « Logs » : état des connexions aux APIs (mode client).

Expose le suivi mémoire des appels à la passerelle MyElectricalData (un enregistrement
par type d'appel : code HTTP du dernier appel, durée, erreur) et fusionne les statuts
des exports configurés (Home Assistant, MQTT, VictoriaMetrics) lus en base.

Une ligne par type d'appel côté front, avec le dernier code de réponse (200, 400…).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware import get_current_user
from ..models import User
from ..models.database import get_db
from ..services.api_status import api_status_tracker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api-status", tags=["api-status"])

_EXPORT_LABELS = {
    "home_assistant": "Home Assistant",
    "mqtt": "MQTT",
    "victoriametrics": "VictoriaMetrics",
}


def _export_rows(configs: list[Any]) -> list[dict[str, Any]]:
    """Transforme les configurations d'export en lignes de statut homogènes."""
    rows: list[dict[str, Any]] = []
    for cfg in configs:
        label = _EXPORT_LABELS.get(cfg.export_type, cfg.export_type)
        rows.append(
            {
                "key": f"export:{cfg.id}",
                "label": cfg.name or label,
                "group": "Exports",
                "method": "EXPORT",
                "endpoint": label,
                "status_code": None,
                "ok": (cfg.last_export_status == "success") if cfg.last_export_status else None,
                "last_at": cfg.last_export_at.isoformat() if cfg.last_export_at else None,
                "duration_ms": None,
                "error": cfg.last_export_error,
                "count": cfg.export_count or 0,
                "enabled": bool(cfg.is_enabled),
                "status": cfg.last_export_status,
            }
        )
    return rows


@router.get("")
async def get_api_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """État des connexions : appels passerelle + exports configurés."""
    snapshot = api_status_tracker.snapshot()
    calls = list(snapshot["calls"])

    # Statuts des exports (Home Assistant, MQTT, VictoriaMetrics) lus en base locale
    try:
        from ..models.client_mode import ExportConfig  # import tardif : présent seulement en mode client

        result = await db.execute(select(ExportConfig).order_by(ExportConfig.name))
        calls.extend(_export_rows(list(result.scalars().all())))
    except Exception as error:  # pas de blocage de l'écran si le modèle n'existe pas
        logger.debug(f"[api-status] Statuts d'export indisponibles : {error}")

    calls.sort(key=lambda c: (c.get("group", ""), c.get("label", "")))
    return {
        "success": True,
        "data": {
            "calls": calls,
            "tracked_at": snapshot["tracked_at"],
            "started_at": snapshot["started_at"],
        },
    }
