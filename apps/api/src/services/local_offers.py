"""Rafraîchissement local des offres tarifaires (MED-165).

Mode client avec `LOCAL_OFFERS_ENABLED` : les fournisseurs et les offres viennent des scrapers
locaux (`services/price_scrapers`) au lieu du miroir de la passerelle — `services/sync.py` ignore
la synchro de ces deux tables tant que le drapeau est levé (sinon la passerelle écraserait les prix
scrapés au passage suivant).

Un passage rafraîchit les offres des fournisseurs scrapeables, ferme les grilles remplacées sur
leur ligne de produit puis relance le nettoyage MED-159. Il est déclenché par le cron quotidien du
planificateur client (et au démarrage), ou à la demande par `POST /energy/offers/local-refresh`.

Seuls les fournisseurs dotés d'un scraper sont rafraîchis : les grilles des autres (contributions,
données de la passerelle) ne sont plus jamais mises à jour et sont fermées par les règles du
nettoyage quand elles sont périmées.
"""
import asyncio
import logging
from datetime import datetime, UTC
from typing import Any

from ..config import settings

logger = logging.getLogger(__name__)

# Un seul passage à la fois : cron, démarrage et bouton manuel peuvent se croiser
_refresh_lock = asyncio.Lock()

# État du dernier passage, exposé par GET /energy/offers/local-status
_state: dict[str, Any] = {
    "refreshing": False,
    "started_at": None,
    "finished_at": None,
    "results": None,
    "closed": None,
    "error": None,
}


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def status() -> dict[str, Any]:
    """État du rafraîchissement local, pour `GET /energy/offers/local-status`."""
    results: dict[str, Any] = _state["results"] or {}
    return {
        "enabled": settings.local_offers,
        "refreshing": _state["refreshing"],
        "started_at": _iso(_state["started_at"]),
        "finished_at": _iso(_state["finished_at"]),
        "providers": [
            {
                "name": name,
                "success": bool(result.get("success")),
                "offers_created": result.get("offers_created", 0),
                "offers_updated": result.get("offers_updated", 0),
                "error": result.get("error"),
            }
            for name, result in results.items()
        ],
        "closed": _state["closed"],
        "error": _state["error"],
    }


async def refresh(provider: str | None = None) -> dict[str, Any]:
    """Rafraîchit les offres en local (scraping) puis clôt les grilles remplacées.

    Args:
        provider: Fournisseur à rafraîchir (nom exact), ou tous par défaut.

    Returns:
        Compteur du passage : fournisseurs rafraîchis, offres créées/mises à jour, grilles
        fermées par le nettoyage, et `error` si aucun fournisseur n'a pu être rafraîchi.
    """
    if not settings.local_offers:
        return {"success": False, "error": "Offres locales désactivées (LOCAL_OFFERS_ENABLED)"}

    if _refresh_lock.locked():
        return {"success": False, "refreshing": True, "error": "Un rafraîchissement est déjà en cours"}

    # Imports lourds (scrapers, pdfplumber) seulement quand on rafraîchit vraiment
    from ..models.database import async_session_maker
    from .offer_cleanup import close_superseded_offers
    from .price_update_service import PriceUpdateService

    async with _refresh_lock:
        _state.update(
            refreshing=True,
            started_at=datetime.now(UTC),
            finished_at=None,
            results=None,
            closed=None,
            error=None,
        )
        try:
            async with async_session_maker() as db:
                service = PriceUpdateService(db)
                if provider:
                    results = {provider: await service.update_provider(provider, local_mode=True)}
                else:
                    results = await service.update_all_providers(local_mode=True)
                # Grilles remplacées par le scraping, puis toutes les règles MED-159
                closed = await close_superseded_offers(db)
                await db.commit()
        except Exception as exc:  # noqa: BLE001 — l'état doit être renvoyé tel quel
            logger.error("[LOCAL_OFFERS] Échec du rafraîchissement : %s", exc, exc_info=True)
            _state.update(refreshing=False, finished_at=datetime.now(UTC), error=str(exc) or type(exc).__name__)
            return {"success": False, "finished_at": _iso(_state["finished_at"]), "error": _state["error"]}

        refreshed = sum(1 for result in results.values() if result.get("success"))
        # Agrège les fermetures par retrait automatique (MED-165) signalées par chaque fournisseur
        withdrawn_total = sum(
            result.get("offers_closed", 0) for result in results.values() if result.get("success")
        )
        closed = dict(closed or {})
        closed["withdrawn"] = withdrawn_total
        failures = {
            name: result.get("error") or "aucune offre trouvée"
            for name, result in results.items()
            if not result.get("success")
        }
        error = None
        if refreshed == 0 and results:
            error = "Aucun fournisseur rafraîchi : " + "; ".join(f"{n} ({e})" for n, e in failures.items())

        _state.update(
            refreshing=False,
            finished_at=datetime.now(UTC),
            results=results,
            closed=closed,
            error=error,
        )
        logger.info(
            "[LOCAL_OFFERS] %d fournisseur(s) rafraîchi(s), %d grilles fermées%s",
            refreshed,
            closed.get("superseded", 0) + closed.get("period", 0) + closed.get("withdrawn", 0),
            f", {len(failures)} en échec" if failures else "",
        )
        return {
            "success": refreshed > 0 or not results,
            "refreshed": refreshed,
            "failed": len(failures),
            "failures": failures,
            "closed": closed,
            "finished_at": _iso(_state["finished_at"]),
            "error": error,
        }
