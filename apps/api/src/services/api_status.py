"""Suivi en mémoire des appels sortants de l'application (écran « Logs »).

Chaque appel à la passerelle MyElectricalData passe par
``MyElectricalDataAdapter._make_request`` : c'est le point unique où l'on observe
le statut HTTP réel (200, 400, 429, 502…), la durée et l'éventuelle erreur.

Le suivi est volontairement en mémoire (pas de base ni de Redis) : il décrit la
santé des connexions du process courant, se remplit tout seul au fil des appels
et reste borné en taille (une entrée par type d'appel). Il est perdu au
redémarrage, ce qui est le comportement attendu d'un écran de diagnostic.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class ApiCallRecord:
    """Dernier état connu d'un type d'appel (une ligne de l'écran Logs)."""

    key: str
    label: str
    group: str
    method: str = ""
    endpoint: str = ""
    status_code: int | None = None
    ok: bool | None = None
    last_at: str | None = None
    duration_ms: int | None = None
    error: str | None = None
    count: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "group": self.group,
            "method": self.method,
            "endpoint": self.endpoint,
            "status_code": self.status_code,
            "ok": self.ok,
            "last_at": self.last_at,
            "duration_ms": self.duration_ms,
            "error": self.error,
            "count": self.count,
        }


# Règles de classement : (motif sur le chemin, libellé, groupe). Premier motif gagnant.
_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"^/enedis/consumption/daily/"), "Consommation journalière", "Enedis"),
    (re.compile(r"^/enedis/consumption/detail/"), "Consommation détaillée", "Enedis"),
    (re.compile(r"^/enedis/power/"), "Puissance maximale", "Enedis"),
    (re.compile(r"^/enedis/production/daily/"), "Production journalière", "Enedis"),
    (re.compile(r"^/enedis/production/detail/"), "Production détaillée", "Enedis"),
    (re.compile(r"^/enedis/contract/"), "Contrat", "Enedis"),
    (re.compile(r"^/enedis/address/"), "Adresse", "Enedis"),
    (re.compile(r"^/enedis/(?:customer|contact)/"), "Client / contact", "Enedis"),
    (re.compile(r"^/enedis/cache/"), "Vidage du cache", "Enedis"),
    (re.compile(r"^/enedis/"), "Autre appel Enedis", "Enedis"),
    (re.compile(r"^/tempo/forecast"), "Tempo — prévisions", "Tempo"),
    (re.compile(r"^/tempo/remaining"), "Tempo — jours restants", "Tempo"),
    (re.compile(r"^/tempo/days"), "Tempo — calendrier", "Tempo"),
    (re.compile(r"^/tempo"), "Tempo", "Tempo"),
    (re.compile(r"^/zen-flex"), "Zen Flex", "Zen Flex"),
    (re.compile(r"^/ecowatt/forecast"), "EcoWatt — prévisions", "EcoWatt"),
    (re.compile(r"^/ecowatt"), "EcoWatt", "EcoWatt"),
    (re.compile(r"^/energy/providers"), "Fournisseurs d'énergie", "Offres"),
    (re.compile(r"^/energy/offers"), "Offres d'énergie", "Offres"),
    (re.compile(r"^/consumption-france"), "Consommation France", "France"),
    (re.compile(r"^/generation-forecast"), "Prévisions de production", "France"),
    (re.compile(r"^/admin/shared-pdls"), "PDL partagés", "Compte"),
    (re.compile(r"^/contribute"), "Contribution", "Compte"),
    (re.compile(r"^/sync/status"), "Statut de synchronisation", "Compte"),
    (re.compile(r"^/sync"), "Synchronisation", "Compte"),
    (re.compile(r"^/account"), "Compte", "Compte"),
    (re.compile(r"^/pdl"), "Liste des PDL", "Enedis"),
]


def classify(endpoint: str) -> tuple[str, str, str]:
    """Renvoie ``(clé, libellé, groupe)`` pour un chemin de passerelle.

    La clé ne contient ni PDL ni identifiant : une ligne par *type* d'appel,
    comme demandé sur l'écran Logs.
    """
    path = endpoint.split("?", 1)[0]
    for pattern, label, group in _RULES:
        if pattern.search(path):
            # Clé stable = groupe + libellé (sert d'identifiant côté front)
            key = f"{group}:{label}"
            return key, label, group
    # Repli : deux premiers segments du chemin
    parts = [p for p in path.split("/") if p][:2]
    key = "/".join(parts) or "root"
    label = key
    return key, label, "Autre"


class ApiStatusTracker:
    """Registre mémoire, borné (une entrée par type d'appel), protégé par un verrou."""

    def __init__(self) -> None:
        self._records: dict[str, ApiCallRecord] = {}
        self._lock = threading.Lock()
        self._started_at = datetime.now(UTC).isoformat()

    def record(
        self,
        endpoint: str,
        *,
        method: str,
        status_code: int | None,
        ok: bool,
        duration_ms: int | None,
        error: str | None = None,
    ) -> None:
        try:
            key, label, group = classify(endpoint)
            now = datetime.now(UTC).isoformat()
            with self._lock:
                rec = self._records.get(key)
                if rec is None:
                    rec = ApiCallRecord(key=key, label=label, group=group)
                    self._records[key] = rec
                rec.method = method
                rec.endpoint = _clean_endpoint(endpoint)
                rec.status_code = status_code
                rec.ok = ok
                rec.last_at = now
                rec.duration_ms = duration_ms
                rec.error = error
                rec.count += 1
        except Exception:  # jamais de bruit dans le chemin d'appel
            pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            calls = [rec.as_dict() for rec in self._records.values()]
        # Tri : groupes puis libellés, pour un affichage stable
        calls.sort(key=lambda c: (c["group"], c["label"]))
        return {
            "calls": calls,
            "tracked_at": datetime.now(UTC).isoformat(),
            "started_at": self._started_at,
        }

    def reset(self) -> None:
        with self._lock:
            self._records.clear()


def _clean_endpoint(endpoint: str) -> str:
    """Gabarit d'URL lisible : les nombres à 14 chiffres (PDL) sont masqués."""
    path = endpoint.split("?", 1)[0]
    return re.sub(r"\d{14}", "{pdl}", path)


# Singleton partagé par l'adaptateur et le routeur
api_status_tracker = ApiStatusTracker()


def record_call(
    endpoint: str,
    *,
    method: str,
    status_code: int | None,
    ok: bool,
    duration_ms: int | None,
    error: str | None = None,
) -> None:
    """Raccourci utilisé par l'adaptateur."""
    api_status_tracker.record(
        endpoint,
        method=method,
        status_code=status_code,
        ok=ok,
        duration_ms=duration_ms,
        error=error,
    )
