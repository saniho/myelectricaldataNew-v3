"""Jours de Paris partagés des grilles tarifaires (MED-159).

`routers/energy_offers.py` les réimporte : les tests et le reste du code y accèdent
toujours sous forme `energy_offers.end_of_day`, sans dépendance d'un routeur depuis
les services.
"""
from datetime import date, datetime, time, UTC
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def start_of_day(day: date) -> datetime:
    """Minuit d'un jour à l'heure de Paris, en UTC (convention du valid_from d'une grille)."""
    return datetime.combine(day, time(0), tzinfo=PARIS).astimezone(UTC)


def paris_day(instant: datetime) -> date:
    """Jour de Paris d'un instant ; un instant sans fuseau est lu en UTC."""
    aware = instant if instant.tzinfo else instant.replace(tzinfo=UTC)
    return aware.astimezone(PARIS).date()


def end_of_day(day: date) -> datetime:
    """Dernière seconde d'un jour à l'heure de Paris, en UTC.

    Une offre close « au 31/07 » reste en vigueur tout le 31/07 pour le simulateur et
    l'export HA, qui comparent valid_to à l'instant présent ; le front, lui, lit le jour
    'YYYY-MM-DD'.
    """
    return datetime.combine(day, time(23, 59, 59), tzinfo=PARIS).astimezone(UTC)
