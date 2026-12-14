"""Clôture des grilles tarifaires périmées (MED-159).

Deux signaux, aucun supprimé (l'historique est conservé, seule la date `valid_to` est posée) :

- **Successeur** (règle A) : une grille ouverte dont la même ligne de produit
  (`offer_line`, MED-159) possède une grille plus récente ouverte est close à la veille de
  celle-ci — "Ecodigo Elec Juillet 2026" cède la place à "… Septembre 2026".
- **Période finie** (règle B) : un nom daté ("Printemps 2026", "automne 2026"…) dont la
  période déclarée est terminée, alors que la grille n'a pas été rafraîchie depuis
  `STALE_PRICE_DAYS` jours, est close en fin de période. Un nom daté dont la grille a
  commencé après la fin de la période ("UFC 2025" publié en février 2026) ne conclut à
  rien et n'est jamais touché, et une grille fraîchement rafraîchie (prix mis à jour
  depuis moins de `STALE_PRICE_DAYS` jours) reste ouverte : son nom ne prouve pas sa
  fin de commercialisation.

Idempotent : ne s'applique qu'aux grilles encore ouvertes (`valid_to` absent). La
clôture ne touche jamais `is_active`, qui est réécrit par la synchro miroir : seul
`valid_to` survit à la synchronisation des offres (MED-159). `closure_reason` (MED-165)
porte le motif — lui aussi non réécrit par la synchro — pour le compteur du catalogue.
"""
import logging
import re
from calendar import monthrange
from datetime import date, datetime, timedelta, UTC

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import EnergyOffer
from .offer_dates import end_of_day, paris_day
from .offer_names import offer_line

logger = logging.getLogger(__name__)

# Prix non rafraîchis depuis plus de ce délai + période déclarée finie = grille abandonnée
STALE_PRICE_DAYS = 90

_YEAR = re.compile(r"\b(20\d\d)\b")

# Fin de saison : dernier mois inclus de chaque saison nommée dans un nom d'offre
_SEASON_END_MONTH = {"printemps": 5, "ete": 8, "automne": 11}  # hiver : février de l'année suivante

_MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def _plain(text: str) -> str:
    """Minuscules sans accents, pour comparer un nom d'offre aux jetons français."""
    import unicodedata

    normalized = unicodedata.normalize("NFD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c)).lower()


def declared_period_end(name: str | None) -> date | None:
    """Fin de la période déclarée dans le nom d'une offre, ou None s'il n'y en a pas.

    "Ecodigo Elec Juillet 2026" → 31/07/2026, "… Printemps 2026 …" → 31/05/2026,
    "… (automne 2026)" → 30/11/2026, "… Hiver 2026" → 28/02/2027, "UFC 2025" → 31/12/2025.
    """
    if not name:
        return None
    plain = _plain(name)
    year_match = _YEAR.search(plain)
    if not year_match:
        return None
    year = int(year_match.group(1))

    for season, end_month in _SEASON_END_MONTH.items():
        if re.search(rf"\b{season}\b", plain):
            return date(year, end_month, monthrange(year, end_month)[1])
    if re.search(r"\bhiver\b", plain):
        # Hiver civile : de décembre à février de l'année suivante
        return date(year + 1, 2, monthrange(year + 1, 2)[1])
    for month_name, month_number in _MONTHS.items():
        if re.search(rf"\b{month_name}\b", plain):
            return date(year, month_number, monthrange(year, month_number)[1])
    return date(year, 12, 31)


def _paris_day_or_none(offer: EnergyOffer) -> date | None:
    return paris_day(offer.valid_from) if offer.valid_from else None


def _is_stale(offer: EnergyOffer, now: datetime) -> bool:
    """Grille dont les prix n'ont pas été rafraîchis depuis `STALE_PRICE_DAYS` jours."""
    if offer.price_updated_at is None:
        return True
    updated = offer.price_updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return now - updated > timedelta(days=STALE_PRICE_DAYS)


async def close_superseded_offers(db: AsyncSession, *, now: datetime | None = None) -> dict[str, int]:
    """Clôt les grilles périmées (règle A puis règle B). Ne commit pas : l'appelant décide.

    Returns:
        Compteurs {"superseded": règles A, "period": règle B}
    """
    now = now or datetime.now(UTC)
    today = paris_day(now)

    result = await db.execute(select(EnergyOffer).where(EnergyOffer.valid_to.is_(None)))
    open_offers = list(result.scalars().all())

    counts = {"superseded": 0, "period": 0}

    # --- Règle A : même ligne de produit, grille plus récente ouverte ---
    groups: dict[tuple, list[EnergyOffer]] = {}
    for offer in open_offers:
        # Nom réduit à des jetons datés : la ligne ne désigne rien, on retombe sur le nom
        line = offer_line(offer.name) or (offer.name or "").strip().lower()
        key = (offer.provider_id, offer.offer_type, offer.power_kva, line)
        groups.setdefault(key, []).append(offer)

    for members in groups.values():
        if len(members) < 2:
            continue
        days = {id(offer): _paris_day_or_none(offer) for offer in members}
        for offer in members:
            offer_day = days[id(offer)]
            successor_days = [
                days[id(other)]
                for other in members
                if other is not offer and days[id(other)] is not None
                and (offer_day is None or days[id(other)] > offer_day)
            ]
            if not successor_days:
                continue
            # La grille précédente couvre toute la veille du successeur le plus proche
            offer.valid_to = end_of_day(min(successor_days) - timedelta(days=1))
            offer.closure_reason = "superseded"
            counts["superseded"] += 1

    # --- Règle B : période déclarée finie et grille non rafraîchie ---
    for offer in open_offers:
        if offer.valid_to is not None:  # déjà close par la règle A
            continue
        period_end = declared_period_end(offer.name)
        if period_end is None or period_end >= today:
            continue
        offer_day = _paris_day_or_none(offer)
        if offer_day is not None and offer_day > period_end:
            continue  # nom daté mais grille publiée après : le nom ne décrit pas sa validité
        if not _is_stale(offer, now):
            continue  # prix récemment rafraîchis : la grille est entretenue
        offer.valid_to = end_of_day(period_end)
        offer.closure_reason = "period"
        counts["period"] += 1

    total = counts["superseded"] + counts["period"]
    if total:
        logger.info(
            "[OFFER_CLEANUP] %d grille(s) périmée(s) close(s) : %d successeur, %d période finie",
            total, counts["superseded"], counts["period"],
        )
    return counts
