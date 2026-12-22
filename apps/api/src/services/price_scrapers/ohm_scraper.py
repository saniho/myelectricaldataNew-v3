"""OHM — grilles tarifaires PDF (prix TTC) : découverte et parsing positionnel.

Phase 4 (issue #1) : les grilles d'OHM sont ajoutées et retirées sans intervention
manuelle. Les prix sont en TTC, dans les centimes d'euros sur les documents.

Découverte
----------
1. les pages d'offre (`scraper_urls`, par défaut ``/offre/electricite``) livrent les URL
   ``/grilles/elec/YYYY/MM/ELEC-*.pdf`` ;
2. chaque slug du `CATALOGUE` — et chaque slug inconnu trouvé sur une page — est sondé
   mois par mois, du plus récent au plus ancien (`PROBE_MONTHS` mois). Le sondage est
   indispensable : la page d'offre sert parfois une grille antérieure (EXTRA_ECO en mai
   2026 alors que celle de juillet existe déjà), et elle ne liste pas toutes les offres ;
3. un slug inconnu du catalogue est une nouvelle offre : son nom dérive du slug et sa
   grille est publiée telle quelle (les types inattendus d'un slug connu sont ignorés).

Parsing (aucun OCR)
-------------------
Sur chaque page, une grille tarifaire se reconnaît à son en-tête : une ligne portant au
moins deux paires `HTT`/`TTC` (abonnement puis prix). La colonne de puissance est la série
d'entiers 3..36 alignés à gauche de l'en-tête. Chaque paire donne une colonne : on ne garde
que la valeur `TTC`. Le nombre de colonnes de prix donne le type de l'offre :
1 → BASE, 2 → HC_HP, 3 → HC_NUIT_WEEKEND, 4 → SEASONAL (hiver puis été, HP puis HC).

Une cellule fusionnée publie son prix une seule fois, centré sur le bloc de lignes qu'elle
couvre : les prix sont répartis en blocs contigus minimisant la distance entre le centre du
prix et le centre du bloc. Les traits de cellule ne suffisent pas — les lignes de zèbre
traversent la colonne des prix.

Grille publiée mais non extractible (page rasterisée, mise en page inconnue) : la ligne
attendue est déclarée dans `unreadable_lines`. La détection de retrait la traite comme
« toujours vendue » au lieu de « retirée » : tant qu'on ne sait pas lire une grille, on ne
conclut rien sur son absence.
"""
from __future__ import annotations

import asyncio
import io
import re
from datetime import UTC, datetime
from typing import Any, Dict, List, Set, Tuple
from urllib.parse import urljoin

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

BASE_URL = "https://ohm-energie.com"
GRIDS_PATH = "/grilles/elec/"
OFFER_PAGE = "https://ohm-energie.com/offre/electricite"

# Fenêtre de sondage des grilles : du mois courant vers le passé
PROBE_MONTHS = 24
PROBE_CONCURRENCY = 8

# slug PDF -> (nom en base, types de grille attendus sur ce document)
CATALOGUE: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "ELEC-Classique": ("Classique", ("BASE", "HC_HP")),
    "ELEC-EXTRA_ECO": ("Extra Eco", ("BASE", "HC_HP")),
    "ELEC-PremiOhm": ("Premi'Ohm", ("BASE", "HC_HP")),
    "ELEC-Serenite_Fixe_1an": ("Sérénité Fixe 1 an", ("BASE", "HC_HP")),
    "ELEC-Serenite_Fixe_2ans": ("Sérénité Fixe 2 ans", ("BASE", "HC_HP")),
    "ELEC-weekend_fixe": ("Week-end", ("HC_NUIT_WEEKEND",)),
    "ELEC-OhmSaisons": ("Ohm Saisons", ("SEASONAL",)),
    # Grille 2027 du même produit : son tableau est rasterisé (pas de texte à extraire).
    "ELEC-OhmSaisons_2027": ("Ohm Saisons", ("SEASONAL",)),
    "ELEC-Prix_Reserve": ("Prix Réservé", ("BASE", "HC_HP")),
}

# Nombre de colonnes de prix de la grille -> type d'offre
GROUP_TYPES = {1: "BASE", 2: "HC_HP", 3: "HC_NUIT_WEEKEND", 4: "SEASONAL"}

_NUM = re.compile(r"^\d{1,2},\d{2,4}$")
_INT = re.compile(r"^\d{1,2}$")
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)

# Codes HTTP qui prouvent qu'une grille n'est pas publiée pour le mois sondé
_ABSENT = (404, 403, 410, 451)


def _month_keys(count: int) -> List[str]:
    """Mois récents, du plus récent au plus ancien : ``["2026/12", "2026/11", ...]``."""
    now = datetime.now(UTC)
    year, month = now.year, now.month
    keys: List[str] = []
    for _ in range(count):
        keys.append(f"{year:04d}/{month:02d}")
        month -= 1
        if month == 0:
            month, year = 12, year - 1
    return keys


def _slug_of(url: str) -> str:
    """``.../grilles/elec/2026/08/ELEC-Classique.pdf`` -> ``ELEC-Classique``."""
    return re.sub(r"\.pdf$", "", url.rstrip("/").rsplit("/", 1)[-1], flags=re.IGNORECASE)


def _month_of(url: str) -> str:
    """``2026/08`` pour trier les grilles de la plus ancienne à la plus récente."""
    match = re.search(r"/(\d{4})/(\d{2})/", url)
    return f"{match.group(1)}/{match.group(2)}" if match else ""


def _name_from_slug(slug: str) -> str:
    """Nom d'une offre découverte hors catalogue : ``ELEC-Nouvelle_Offre`` -> ``Nouvelle Offre``."""
    raw = slug[5:] if slug.upper().startswith("ELEC-") else slug
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", raw)).strip().title()


# Ordre de publication d'une grille saisonnière : hiver HP, hiver HC, été HP, été HC
SEASONAL_FIELDS = (
    "hp_price_winter",
    "hc_price_winter",
    "hp_price_summer",
    "hc_price_summer",
)


def _price_fields(
    offer_type: str, prices: List[float], labels: List[str] | None = None
) -> Dict[str, float] | None:
    """Champs tarifaires d'une grille, en convertissant les centimes d'euros en euros/kWh.

    Pour une grille saisonnière, l'ordre des colonnes est relu dans les en-têtes
    (`_seasonal_mapping`) : le repli sur l'ordre de publication n'est utilisé que si les
    en-têtes ne se laissent pas lire.
    """
    def euro(cents: float) -> float:
        return round(cents / 100.0, 6)

    if offer_type == "BASE" and len(prices) == 1:
        return {"base_price": euro(prices[0])}
    if offer_type == "HC_HP" and len(prices) >= 2:
        return {"hp_price": euro(prices[0]), "hc_price": euro(prices[1])}
    if offer_type == "HC_NUIT_WEEKEND" and len(prices) >= 3:
        weekend = euro(prices[2])
        return {
            "hp_price": euro(prices[0]),
            "hc_price": euro(prices[1]),
            "hp_price_weekend": weekend,
            "hc_price_weekend": weekend,
        }
    if offer_type == "SEASONAL" and len(prices) >= 4:
        mapping = _seasonal_mapping(labels or [])
        return dict(zip(mapping, (euro(price) for price in prices[:4])))
    return None


def _seasonal_mapping(labels: List[str]) -> Tuple[str, ...]:
    """Champ tarifaire de chaque colonne d'une grille saisonnière, d'après ses en-têtes.

    Repli sur l'ordre de publication (hiver HP, hiver HC, été HP, été HC) quand les
    en-têtes ne se laissent pas lire : un ordre de colonnes incohérent est refusé.
    """
    if len(labels) != 4:
        return SEASONAL_FIELDS
    kinds: List[str | None] = []
    seasons: List[str | None] = []
    for label in labels:
        low = label.lower()
        kinds.append("hc" if "creuses" in low else "hp" if "pleines" in low else None)
        if any(token in low for token in ("novembre", "mars", "hiver")):
            seasons.append("winter")
        elif any(token in low for token in ("avril", "octobre", "ete", "été")):
            seasons.append("summer")
        else:
            seasons.append(None)
    for start in (0, 2):  # chaque saison se lit sur une paire HP/HC
        known = [season for season in seasons[start : start + 2] if season]
        season = known[0] if known else ("winter" if start == 0 else "summer")
        seasons[start] = seasons[start + 1] = season
        if kinds[start] is None:
            kinds[start] = "hp"
        if kinds[start + 1] is None:
            kinds[start + 1] = "hc"
    mapping = tuple(
        f"{kind}_price_{'winter' if season == 'winter' else 'summer'}"
        for kind, season in zip(kinds, seasons)  # type: ignore[arg-type]
    )
    return mapping if len(set(mapping)) == 4 else SEASONAL_FIELDS


# --------------------------------------------------------------------------- Parsing PDF


def _words_of(page: Any) -> List[Dict[str, Any]]:
    """Mots de la page : `x_tolerance` fusionne les caractères éclatés des fontes OHM."""
    return page.extract_words(x_tolerance=10, y_tolerance=4)


def _lines_of(words: List[Dict[str, Any]], tolerance: float = 3.0) -> List[Dict[str, Any]]:
    """Groupe les mots en lignes : les `HTT`/`TTC` d'un en-tête peuvent être décalés d'1 pt."""
    lines: List[Dict[str, Any]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and word["top"] - lines[-1]["_max_top"] <= tolerance:
            lines[-1]["words"].append(word)
            lines[-1]["_max_top"] = max(lines[-1]["_max_top"], word["top"])
        else:
            lines.append({"words": [word], "_max_top": word["top"]})
    return lines


def _find_header(lines: List[Dict[str, Any]]) -> Tuple[float, List[Tuple[Dict, Dict]]] | None:
    """En-tête d'une grille : la ligne la plus riche en paires `HTT`/`TTC`.

    Retourne le bas de la ligne d'en-tête et les paires `(HTT, TTC)` de gauche à droite.
    """
    best: Tuple[float, List[Dict], List[Dict], List[Dict]] | None = None
    for line in lines:
        words = line["words"]
        htts = [w for w in words if w["text"].upper().startswith("HTT")]
        ttcs = [w for w in words if w["text"].upper().startswith("TTC")]
        if len(htts) >= 2 and len(htts) == len(ttcs):
            if best is None or len(htts) > len(best[1]):
                best = (line["_max_top"], words, htts, ttcs)
    if best is None:
        return None
    y, words, _htts, _ttcs = best
    groups: List[Tuple[Dict, Dict]] = []
    pending: Dict | None = None
    for word in sorted(words, key=lambda w: w["x0"]):
        upper = word["text"].upper()
        if upper.startswith("HTT"):
            pending = word
        elif upper.startswith("TTC") and pending is not None:
            groups.append((pending, word))
            pending = None
    return (y, groups) if len(groups) >= 2 else None


def _find_rows(
    words: List[Dict[str, Any]], header_y: float, x_left: float
) -> List[Tuple[float, int]] | None:
    """Colonne de puissance : entiers 3..36 alignés sous l'en-tête, à gauche des prix."""
    candidates: List[Tuple[float, float, int]] = []
    for word in words:
        if word["top"] <= header_y + 4 or not _INT.match(word["text"]):
            continue
        value = int(word["text"])
        if not 3 <= value <= 36:
            continue
        center_x = (word["x0"] + word["x1"]) / 2
        if center_x >= x_left - 5:
            continue
        candidates.append((word["top"] + (word["bottom"] - word["top"]) / 2, center_x, value))
    if len(candidates) < 8:
        return None
    xs = sorted(candidate[1] for candidate in candidates)
    modal_x = xs[len(xs) // 2]
    candidates = [c for c in candidates if abs(c[1] - modal_x) <= 5]
    candidates.sort()
    # Plus longue série contiguë (les puissances s'enchaînent à ~16 pt)
    runs, current = [], [candidates[0]]
    for candidate in candidates[1:]:
        if candidate[0] - current[-1][0] <= 40:
            current.append(candidate)
        else:
            runs.append(current)
            current = [candidate]
    runs.append(current)
    run = max(runs, key=len)
    return [(center_y, value) for center_y, _, value in run] if len(run) >= 8 else None


def _split_cells(tokens: List[Tuple[float, float]], row_ys: List[float]) -> List[List[int]] | None:
    """Répartit des prix fusionnés sur des blocs de lignes contigus.

    Chaque prix étant centré verticalement dans son bloc, on cherche les coupures qui
    minimisent la somme des distances `centre du prix - centre du bloc`.
    """
    count, rows = len(tokens), len(row_ys)
    if count == 0 or count > rows:
        return None
    if count == 1:
        return [list(range(rows))]

    def block_cost(token_y: float, start: int, end: int) -> float:
        block = row_ys[start:end]
        return abs(token_y - sum(block) / len(block))

    infinity = float("inf")
    previous = [infinity] * (rows + 1)
    for end in range(1, rows - (count - 1) + 1):
        previous[end] = block_cost(tokens[0][0], 0, end)
    traces: List[List[int | None]] = [None]  # le premier token commence toujours à 0

    for index in range(1, count):
        current = [infinity] * (rows + 1)
        from_row: List[int | None] = [None] * (rows + 1)
        for end in range(index + 1, rows - (count - 1 - index) + 1):
            best, best_start = infinity, None
            for start in range(index, end):
                if previous[start] == infinity:
                    continue
                cost = previous[start] + block_cost(tokens[index][0], start, end)
                if cost < best:
                    best, best_start = cost, start
            current[end], from_row[end] = best, best_start
        traces.append(from_row)
        previous = current

    if previous[rows] == infinity:
        return None
    blocks: List[List[int] | None] = [None] * count
    end = rows
    for index in range(count - 1, -1, -1):
        start = 0 if index == 0 else traces[index][end]
        if start is None:
            return None
        blocks[index] = list(range(start, end))
        end = start
    if end != 0 or any(block is None for block in blocks):
        return None
    return [block for block in blocks if block is not None]


def _extract_table(page: Any) -> Dict[str, Any] | None:
    """Grille tarifaire d'une page, ou None si la page n'en porte pas.

    Retourne les lignes `(centre_y, puissance)`, l'abonnement TTC par ligne, les prix TTC
    par colonne et les en-têtes de colonnes.
    """
    words = _words_of(page)
    header = _find_header(_lines_of(words))
    if header is None:
        return None
    header_y, groups = header
    x_left = min(htt["x0"] for htt, _ttc in groups)
    rows = _find_rows(words, header_y, x_left)
    if rows is None:
        return None
    row_ys = [center_y for center_y, _power in rows]

    # Une colonne = de l'en-tête HTT à l'en-tête TTC (les deux valeurs coexistent)
    intervals = [(htt["x0"] - 2, ttc["x1"] + 2) for htt, ttc in groups]
    centres = [
        ((htt["x0"] + htt["x1"]) / 2, (ttc["x0"] + ttc["x1"]) / 2) for htt, ttc in groups
    ]

    def group_of(word: Dict[str, Any]) -> int | None:
        center_x = (word["x0"] + word["x1"]) / 2
        best, best_distance = None, None
        for index, (start, end) in enumerate(intervals):
            distance = 0 if start <= center_x <= end else (start - center_x if center_x < start else center_x - end)
            if best_distance is None or distance < best_distance:
                best, best_distance = index, distance
        return best if best_distance is not None and best_distance <= 25 else None

    columns: List[List[Tuple[float, float, float]]] = [[] for _ in groups]
    for word in words:
        if not _NUM.match(word["text"]) or word["top"] <= header_y + 4:
            continue
        index = group_of(word)
        if index is None:
            continue
        center_x = (word["x0"] + word["x1"]) / 2
        # Une cellule fusionnée publie HTT puis TTC : on ne garde que la colonne TTC.
        if center_x < (centres[index][0] + centres[index][1]) / 2:
            continue
        center_y = word["top"] + (word["bottom"] - word["top"]) / 2
        columns[index].append((center_y, center_x, float(word["text"].replace(",", "."))))

    # Abonnement : une valeur TTC par ligne de puissance
    subscriptions: Dict[int, float] = {}
    for center_y, _center_x, value in columns[0]:
        row = min(range(len(row_ys)), key=lambda i: abs(row_ys[i] - center_y))
        if abs(row_ys[row] - center_y) <= 8:
            subscriptions.setdefault(row, value)

    price_columns: List[Dict[int, float]] = []
    for column in columns[1:]:
        tokens = sorted((center_y, value) for center_y, _x, value in column)
        blocks = _split_cells(tokens, row_ys)
        if blocks is None:
            return None
        prices: Dict[int, float] = {}
        for (_center_y, value), block in zip(tokens, blocks):
            for row in block:
                prices[row] = value
        price_columns.append(prices)

    labels = [
        " ".join(
            word["text"]
            for word in words
            if header_y - 90 < word["top"] < header_y
            and start - 30 <= (word["x0"] + word["x1"]) / 2 <= end + 30
        )
        for start, end in intervals
    ]

    return {
        "rows": rows,
        "n_groups": len(groups),
        "subscriptions": subscriptions,
        "price_columns": price_columns,
        "labels": labels,
    }


# ------------------------------------------------------------------------- Scraper OHM


class OHMPriceScraper(BasePriceScraper):
    """Grilles tarifaires d'OHM Énergie, lues sur les PDF publics de l'offre."""

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("OHM")
        # Pages d'offre à inspecter (ou URL de PDF imposées par l'administration) ;
        # renseignées dans `energy_providers.scraper_urls` quand la base est vide.
        self.scraper_urls = scraper_urls or [OFFER_PAGE]

    async def fetch_offers(self) -> List[OfferData]:
        """Découvre les grilles OHM, les télécharge et les extrait.

        Pose `site_read` seulement si toutes les sources ont été lues sans erreur : c'est
        alors seulement que l'absence d'une ligne prouve qu'elle n'est plus vendue.
        """
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.unreadable_lines: Set[Tuple[str, str]] = set()
        self.site_read = False

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                candidates = await self._discover(client)
                if not candidates:
                    self.errors.append("aucune grille tarifaire découverte sur ohm-energie.com")
                    return []
                offers = await self._read_all(client, candidates)
        except Exception as exc:  # noqa: BLE001 — une lecture partielle ne prouve rien
            self.logger.error(f"Échec du scraping OHM : {exc}", exc_info=True)
            self.errors.append(str(exc))
            return []

        for warning in self.warnings:
            self.logger.warning(warning)
        if not offers:
            self.errors.append("aucune grille OHM lisible")
            return []
        if self.errors:
            self.logger.warning(
                f"Lecture partielle OHM, fermeture de retrait désactivée : {' | '.join(self.errors)}"
            )
            return offers

        self.site_read = True
        return offers

    async def validate_data(self, offers: List[OfferData]) -> bool:
        """Contrôle des grilles OHM avant enregistrement (prix TTC, puissances 3..36 kVA)."""
        if not offers:
            return False

        for offer in offers:
            if not offer.name or offer.offer_type not in GROUP_TYPES.values():
                self.logger.error(f"Offre OHM incomplète : {offer.name} / {offer.offer_type}")
                return False
            if offer.subscription_price <= 0:
                self.logger.error(f"Abonnement OHM invalide : {offer.name} {offer.power_kva} kVA")
                return False
            if offer.power_kva is None or not 3 <= offer.power_kva <= 36:
                self.logger.error(f"Puissance OHM invalide : {offer.name} {offer.power_kva}")
                return False

            prices = [
                offer.base_price,
                offer.hp_price,
                offer.hc_price,
                offer.hp_price_weekend,
                offer.hc_price_weekend,
                offer.hp_price_winter,
                offer.hc_price_winter,
                offer.hp_price_summer,
                offer.hc_price_summer,
            ]
            required = {
                "BASE": [offer.base_price],
                "HC_HP": [offer.hp_price, offer.hc_price],
                "HC_NUIT_WEEKEND": [
                    offer.hp_price,
                    offer.hc_price,
                    offer.hp_price_weekend,
                    offer.hc_price_weekend,
                ],
                "SEASONAL": [
                    offer.hp_price_winter,
                    offer.hc_price_winter,
                    offer.hp_price_summer,
                    offer.hc_price_summer,
                ],
            }[offer.offer_type]
            if any(value is None or not 0 < value < 1 for value in required):
                self.logger.error(f"Prix OHM manquant ou hors bornes : {offer.name} {offer.offer_type}")
                return False
            if any(value is not None and value >= 1 for value in prices):
                self.logger.error(f"Prix OHM supérieur à 1 €/kWh : {offer.name} {offer.power_kva}")
                return False

        return True

    # ------------------------------------------------------------------ Découverte

    async def _discover(self, client: httpx.AsyncClient) -> Dict[str, str]:
        """URL des grilles les plus récentes, par slug.

        Les pages d'offre apportent les liens (y compris des slugs inconnus du
        catalogue), le sondage mensuel apporte le mois le plus récent pour chaque slug.
        """
        found: Dict[str, str] = {}
        for source in self.scraper_urls or [OFFER_PAGE]:
            if source.lower().endswith(".pdf"):
                found.setdefault(_slug_of(source), source)
                continue
            try:
                response = await client.get(source)
            except httpx.HTTPError as exc:
                self.errors.append(f"page {source} injoignable : {exc}")
                continue
            if response.status_code != 200:
                self.errors.append(f"page {source} : HTTP {response.status_code}")
                continue
            for href in _HREF.findall(response.text):
                if GRIDS_PATH not in href or not href.lower().endswith(".pdf"):
                    continue
                url = urljoin(source, href)
                found.setdefault(_slug_of(url), url)

        slugs = sorted(set(found) | set(CATALOGUE))
        probed = await asyncio.gather(*(self._probe(client, slug) for slug in slugs))
        for slug, url in zip(slugs, probed):
            if url:
                found[slug] = url

        # Garde-fou anti fermeture de masse : si le sondage ne retrouve qu'une fraction
        # des offres du catalogue, c'est le sondage qui est en échec, pas le site — on ne
        # conclut rien (site_read reste faux, aucune ligne n'est fermée). Une grille imposée
        # par l'administration (URL `.pdf`) fait foi : le sondage ne s'applique pas.
        imposees = [source for source in (self.scraper_urls or []) if source.lower().endswith(".pdf")]
        retrouvees = len(set(found) & set(CATALOGUE))
        if not imposees and (retrouvees == 0 or retrouvees * 2 < len(CATALOGUE)):
            self.errors.append(
                f"sondage OHM incomplet : {retrouvees}/{len(CATALOGUE)} offres du catalogue retrouvées"
            )
            return {}
        return found

    async def _probe(self, client: httpx.AsyncClient, slug: str) -> str | None:
        """URL de la grille la plus récente d'un slug, None si aucune dans la fenêtre.

        Un mois sans fichier prouve l'absence ; une erreur réseau ou un code inattendu
        rend la sonde inconclusive et alimente `self.errors` (aucune conclusion).
        """
        for month in _month_keys(PROBE_MONTHS):
            url = f"{BASE_URL}{GRIDS_PATH}{month}/{slug}.pdf"
            status = await self._status(client, url)
            if status is None:
                return None
            if status == 200:
                return url
            if status in _ABSENT:
                continue
            self.errors.append(f"sondage {slug} ({month}) inconclusif : HTTP {status}")
            return None
        return None

    async def _status(self, client: httpx.AsyncClient, url: str) -> int | None:
        """Code HTTP d'une grille, None si la sonde n'a pas abouti (erreur enregistrée)."""
        try:
            response = await client.head(url)
            if response.status_code in (405, 501):  # HEAD refusé : on retente en GET
                response = await client.get(url)
        except httpx.HTTPError as exc:
            self.errors.append(f"{url} injoignable : {exc}")
            return None
        return response.status_code

    # ------------------------------------------------------------------ Lecture

    async def _read_all(
        self, client: httpx.AsyncClient, candidates: Dict[str, str]
    ) -> List[OfferData]:
        """Télécharge et extrait chaque grille, de la plus ancienne à la plus récente.

        Le tri garantit que la dernière grille publiée d'un produit est celle enregistrée
        quand deux documents couvrent la même offre (OHM Saisons 2026 et 2027).
        """
        offers: List[OfferData] = []
        emitted: Set[Tuple[str, str]] = set()
        unreadable: Set[Tuple[str, str]] = set()

        for slug, url in sorted(candidates.items(), key=lambda item: (_month_of(item[1]), item[0])):
            name = self._name_of(slug)
            try:
                response = await client.get(url)
            except httpx.HTTPError as exc:
                self.errors.append(f"{slug} : téléchargement impossible ({exc})")
                continue
            if response.status_code != 200:
                self.errors.append(f"{slug} : HTTP {response.status_code}")
                continue
            if not response.content.startswith(b"%PDF"):
                self.errors.append(f"{slug} : contenu non-PDF ({url})")
                continue
            try:
                result = await run_sync_in_thread(self._parse_pdf, response.content, slug, url)
            except Exception as exc:  # noqa: BLE001 — document illisible : on ne conclut pas
                self.errors.append(f"{slug} : lecture impossible ({exc})")
                continue

            types = result["types"]
            if result["offers"]:
                offers.extend(result["offers"])
                emitted |= {(name, offer_type) for offer_type in types}

            expected = CATALOGUE.get(slug, (name, ()))[1]
            if expected:
                missing = {offer_type for offer_type in expected if offer_type not in types}
                if missing:
                    unreadable |= {(name, offer_type) for offer_type in missing}
                    self.warnings.append(
                        f"{slug} : grille publiée mais non extractible pour {sorted(missing)}"
                    )
            elif not types:
                self.warnings.append(f"{slug} : aucune grille tarifaire reconnue (mise en page ?)")

        # Une ligne n'est déclarée illisible que si aucun autre document ne l'a produite
        self.unreadable_lines = {
            key for key in unreadable if key not in emitted
        }
        for name, offer_type in sorted(self.unreadable_lines):
            self.logger.warning(
                f"OHM : {name} ({offer_type}) publiée mais illisible — absence non concluante"
            )
        return offers

    def _name_of(self, slug: str) -> str:
        """Nom en base d'un slug : catalogue d'abord, sinon nom dérivé du fichier."""
        entry = CATALOGUE.get(slug)
        return entry[0] if entry else _name_from_slug(slug)

    def _parse_pdf(self, pdf_content: bytes, slug: str, source_url: str) -> Dict[str, Any]:
        """Extrait les grilles d'un document OHM (exécuté hors du thread asyncio).

        Returns:
            {"offers": [OfferData], "types": types réellement exploités}. Un type n'est
            déclaré lu que si au moins une ligne en a été produite : une grille vide compte
            comme non lisible, jamais comme retirée.
        """
        name = self._name_of(slug)
        expected = CATALOGUE.get(slug, (name, ()))[1]
        offers: List[OfferData] = []
        types: Set[str] = set()

        with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
            for page in pdf.pages:
                table = _extract_table(page)
                if table is None:
                    continue
                offer_type = GROUP_TYPES.get(table["n_groups"] - 1)
                if offer_type is None:
                    self.logger.warning(
                        f"{slug} : {table['n_groups'] - 1} colonnes de prix non reconnues, page ignorée"
                    )
                    continue
                if expected and offer_type not in expected:
                    self.logger.warning(
                        f"{slug} : grille {offer_type} inattendue, ignorée (attendu {expected})"
                    )
                    continue
                if offer_type in types:
                    continue
                built = self._offers_from_table(name, offer_type, table, source_url)
                if built:
                    types.add(offer_type)
                    offers.extend(built)

        return {"offers": offers, "types": types}

    def _offers_from_table(
        self, name: str, offer_type: str, table: Dict[str, Any], source_url: str
    ) -> List[OfferData]:
        """Convertit une grille lisible en offres, ou [] si une seule ligne est incomplète.

        Une grille partielle fermerait les puissances manquantes (règle « supplantée ») :
        on préfère ne rien publier et laisser la ligne déclarée non lisible.
        """
        rows = table["rows"]
        subscriptions = table["subscriptions"]
        price_columns = table["price_columns"]
        if len(rows) < 8:
            self.logger.warning(f"{name} ({offer_type}) : {len(rows)} lignes seulement, grille ignorée")
            return []

        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        description = f"Grille OHM du {today.strftime('%d/%m/%Y')}"
        offers: List[OfferData] = []

        for index, (_center_y, power) in enumerate(rows):
            subscription = subscriptions.get(index)
            prices = [column.get(index) for column in price_columns]
            if subscription is None or subscription <= 0 or any(
                price is None or price <= 0 for price in prices
            ):
                self.logger.error(
                    f"{name} ({offer_type}) {power} kVA : abonnement={subscription} prix={prices}"
                )
                return []
            price_fields = _price_fields(offer_type, prices, table["labels"])  # type: ignore[arg-type]
            if price_fields is None:
                self.logger.error(f"{name} ({offer_type}) : colonnes de prix incohérentes")
                return []
            offers.append(
                OfferData(
                    name=name,
                    offer_type=offer_type,
                    description=f"{description} - {power} kVA",
                    subscription_price=subscription,
                    power_kva=power,
                    valid_from=today,
                    offer_url=source_url,
                    **price_fields,
                )
            )
        return offers
