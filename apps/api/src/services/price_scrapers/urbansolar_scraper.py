"""Urban Solar : les grilles tarifaires particulières publiées en PDF.

Source : `https://www.urbansolarenergy.fr/tarifs/` — trois PDF « particuliers »
tous datés « Au 01/08/2026 » :

- `TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf` : offre Essentielle SMB, deux options
  (BASE et HEURES PLEINES / HEURES CREUSES) dans un même tableau.
- `TARIFS-BV-PARTICULIER-BASE.pdf` : Stockage Virtuel, option BASE.
- `TARIFS-BV-PARTICULIER-HPHC.pdf` : Stockage Virtuel, HEURES PLEINES / CREUSES.

Le PDF professionnel (abonnement en HT seul + part fixe d'acheminement) est hors
périmètre : son URL a été retirée de `scraper_urls` par migration, la convention
du projet étant le TTC.

**Identification par le contenu, jamais par l'URL** (leçon LLUM) :

===============================  ==========================  =============
Contenu du PDF                   Type                        Offres
===============================  ==========================  =============
« TARIFS PARTICULIERS » sans     ``smb``                     SMB Base (9) +
« STOCKAGE VIRTUEL »                                         SMB HP/HC (8)
« STOCKAGE VIRTUEL » sans        ``bv_base``                 BV Base (9)
« CREUSES »
« STOCKAGE VIRTUEL » +           ``bv_hphc``                 BV HP/HC (8)
« CREUSES »
===============================  ==========================  =============

Tout autre document lève ``ValueError`` → la source est comptée en erreur et
``site_read`` reste faux (MED-165) : une grille qu'on ne sait pas lire n'est pas
une grille retirée.

**Lecture positionnelle** : les colonnes sont repérées par plages de coordonnées
``x`` (mise en page figée des PDF datés 01/08/2026), les lignes du tableau par
proximité verticale, et les cellules d'énergie fusionnées par les séparateurs
horizontaux de la colonne (la grille BV Base sépare {3, 6} kVA de {9 → 36} kVA).

**Convention de prix : TTC.** Les PDF publient HT et TTC côte à côte ; on retient
le plus élevé des deux prix d'une cellule (TTC = HT × TVA > HT, toujours) et
l'abonnement de la colonne « (€/mois TTC) ». Aucune conversion.

Chaque puissance sans abonnement publié est écartée (3 kVA absent des options
HP/HC) ; une puissance attendue sans abonnement dans une option BASE, un prix
d'énergie manquant ou une date de grille illisible lève ``ValueError``.
"""
import io
import re
from datetime import UTC, datetime
from typing import Dict, List

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

# Les trois grilles particulières (le PDF professionnel est retiré du périmètre).
SMB_BASE_URL = (
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf"
)
BV_BASE_URL = (
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-BV-PARTICULIER-BASE.pdf"
)
BV_HPHC_URL = (
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-BV-PARTICULIER-HPHC.pdf"
)

# Offres produites par type de document (clé → libellés).
OFFER_INFO = {
    "smb_base": {
        "name": "Urban Solar SMB Base",
        "offer_type": "BASE",
        "description": "Urban Solar - Essentielle SMB - Option Base (particuliers)",
    },
    "smb_hphc": {
        "name": "Urban Solar SMB HP/HC",
        "offer_type": "HC_HP",
        "description": (
            "Urban Solar - Essentielle SMB - Heures Pleines/Heures Creuses (particuliers)"
        ),
    },
    "bv_base": {
        "name": "Urban Solar BV Base",
        "offer_type": "BASE",
        "description": (
            "Urban Solar - Stockage Virtuel - Option Base (particuliers)"
        ),
    },
    "bv_hphc": {
        "name": "Urban Solar BV HP/HC",
        "offer_type": "HC_HP",
        "description": (
            "Urban Solar - Stockage Virtuel - Heures Pleines/Heures Creuses (particuliers)"
        ),
    },
}

# Plages de colonnes (x0 des mots) par type de document — mise en page figée des
# PDF datés « Au 01/08/2026 ». Une colonne vide ou décalée lève ValueError.
_LAYOUTS: Dict[str, Dict[str, tuple]] = {
    "smb": {
        "power": (100, 130),
        "abo_ttc_base": (190, 230),
        "energy_base": (236, 322),
        "abo_ttc_hphc": (385, 420),
        "energy_hp": (425, 478),
        "energy_hc": (478, 540),
    },
    "bv_base": {
        "power": (65, 90),
        "abo_ttc": (258, 295),
        "energy": (310, 435),
    },
    "bv_hphc": {
        "power": (50, 75),
        "abo_ttc": (245, 285),
        "energy_hp": (298, 345),
        "energy_hc": (360, 405),
    },
}

# Puissances connues des grilles Urban Solar : tout autre nombre dans la colonne
# des puissances signale une mise en page changée (erreur, pas de conclusion).
_PUISSANCES_CONNUES = {3, 6, 9, 12, 15, 18, 24, 30, 36}
# Distance verticale max (pt) entre un prix et la ligne de puissance qu'il sert.
_TOL_LIGNE = 5.0

_PUISSANCE = re.compile(r"^\d+$")
_ABONNEMENT = re.compile(r"^\d+,\d{2}$")
_PRIX_KWH = re.compile(r"^\d+,\d{4}$")
_DATE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")


def _nb(texte: str) -> float:
    return float(texte.replace(",", "."))


def _identifier(text: str) -> str:
    """Type de document d'après son contenu (jamais d'après l'URL)."""
    if "TARIFS PARTICULIERS" not in text:
        raise ValueError("grille Urban Solar : titre « TARIFS PARTICULIERS » absent")
    if "STOCKAGE VIRTUEL" not in text:
        return "smb"
    if "CREUSES" in text:
        return "bv_hphc"
    return "bv_base"


def _date_vigueur(text: str) -> datetime:
    """Date de vigueur du PDF : « Au 01/08/2026 »."""
    match = _DATE.search(text)
    if not match:
        raise ValueError("grille Urban Solar : date de vigueur illisible")
    jour, mois, annee = (int(match.group(i)) for i in (1, 2, 3))
    return datetime(annee, mois, jour, tzinfo=UTC)


def _mots_colonne(words: list, plage: tuple, pattern: re.Pattern) -> list[tuple[float, str]]:
    """Mots (y, texte) d'une colonne dont le texte matche `pattern`."""
    x0d, x1d = plage
    return sorted(
        (
            (w["top"], w["text"])
            for w in words
            if x0d <= w["x0"] < x1d and pattern.match(w["text"])
        ),
        key=lambda t: t[0],
    )


def _puissances(words: list, plage: tuple) -> list[tuple[int, float]]:
    """Lignes du tableau : (puissance, y) triées de haut en bas."""
    lignes = [
        (int(txt), y) for y, txt in _mots_colonne(words, plage, _PUISSANCE)
    ]
    if not lignes:
        raise ValueError("grille Urban Solar : colonne des puissances illisible")
    valeurs = [p for p, _ in lignes]
    if valeurs != sorted(set(valeurs)):
        raise ValueError(f"grille Urban Solar : puissances désordonnées {valeurs}")
    if not set(valeurs) <= _PUISSANCES_CONNUES:
        raise ValueError(f"grille Urban Solar : puissances inconnues {valeurs}")
    return lignes


def _abos_par_puissance(
    words: list, plage: tuple, lignes: list[tuple[int, float]]
) -> Dict[int, float]:
    """Abonnement mensuel TTC par puissance (colonne « (€/mois TTC) »)."""
    abos: Dict[int, float] = {}
    for y, txt in _mots_colonne(words, plage, _ABONNEMENT):
        proche = min(lignes, key=lambda ligne: abs(ligne[1] - y))
        if abs(proche[1] - y) > _TOL_LIGNE:
            continue  # note de bas de page hors tableau
        abos[proche[0]] = _nb(txt)
    return abos


def _prix_kwh_colonne(
    lines: list,
    words: list,
    plage: tuple,
    lignes: list[tuple[int, float]],
) -> Dict[int, float]:
    """Prix TTC (€/kWh) d'une colonne d'énergie, fusionnements compris.

    Une cellule fusionnée couvre plusieurs lignes : les séparateurs horizontaux
    strictement à l'intérieur de la colonne délimitent les cellules, chaque
    cellule publie HT et TTC (on retient le plus élevé) et chaque ligne reçoit
    le prix de sa cellule.
    """
    x0d, x1d = plage
    y_min = min(y for _, y in lignes)
    y_max = max(y for _, y in lignes)
    separations = sorted(
        ligne["top"]
        for ligne in lines
        if abs(ligne["top"] - ligne["bottom"]) < 0.5
        and x0d - 2 <= ligne["x0"]
        and ligne["x1"] <= x1d + 2
        and ligne["x1"] - ligne["x0"] > 20
        and y_min < ligne["top"] < y_max
    )

    def cellule(y: float) -> int:
        return sum(1 for s in separations if s < y)

    groupes: Dict[int, List[float]] = {}
    for y, txt in _mots_colonne(words, plage, _PRIX_KWH):
        groupes.setdefault(cellule(y), []).append(_nb(txt))

    prix: Dict[int, float] = {}
    for idx, valeurs in groupes.items():
        if len(valeurs) != 2:
            raise ValueError(
                f"grille Urban Solar : cellule d'énergie avec {len(valeurs)} prix "
                "au lieu de HT + TTC"
            )
        prix[idx] = max(valeurs)  # TTC = HT × TVA > HT

    par_puissance: Dict[int, float] = {}
    for puissance, y in lignes:
        idx = cellule(y)
        if idx not in prix:
            raise ValueError(f"grille Urban Solar : prix kWh absent pour {puissance} kVA")
        par_puissance[puissance] = prix[idx]
    return par_puissance


def _offre(
    cle: str,
    puissance: int,
    abo: float,
    valid_from: datetime,
    url: str,
    base: float | None = None,
    hp: float | None = None,
    hc: float | None = None,
) -> OfferData:
    info = OFFER_INFO[cle]
    return OfferData(
        name=info["name"],
        offer_type=info["offer_type"],
        description=f"{info['description']} - {puissance} kVA",
        subscription_price=abo,
        base_price=base,
        hp_price=hp,
        hc_price=hc,
        power_kva=puissance,
        valid_from=valid_from,
        offer_url=url,
    )


class UrbanSolarPriceScraper(BasePriceScraper):
    """Grilles particulières Urban Solar, parsées par contenu (pdfplumber)."""

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Urban Solar")
        # Périmètre : grilles particuliers uniquement (TTC). Le PDF professionnel
        # (HT seul) est retiré de `scraper_urls` par migration.
        self.scraper_urls = scraper_urls or [SMB_BASE_URL, BV_BASE_URL, BV_HPHC_URL]
        # Sources non lues : `site_read` en découle (MED-165).
        self.errors: List[str] = []

    async def fetch_offers(self) -> List[OfferData]:
        errors: List[str] = []
        par_cle: Dict[tuple, OfferData] = {}

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for url in self.scraper_urls:
                try:
                    response = await client.get(url)
                    if response.status_code != 200:
                        errors.append(f"{url} : HTTP {response.status_code}")
                        self.logger.warning(f"PDF non trouvé: {url}")
                        continue

                    offers = await run_sync_in_thread(self._parse_pdf, response.content, url)

                    if not offers:
                        errors.append(f"{url} : aucune grille lisible")
                        self.logger.warning(f"Aucune offre extraite de {url}")
                        continue

                    self.logger.info(f"Successfully scraped {len(offers)} offers from {url}")
                    for offer in offers:
                        par_cle.setdefault(
                            (offer.name, offer.offer_type, offer.power_kva), offer
                        )
                except Exception as e:
                    errors.append(f"{url} : {e}")
                    self.logger.error(f"Erreur lors du scraping de {url}: {str(e)}")

        all_offers = list(par_cle.values())
        self.errors = errors

        if not all_offers:
            self.logger.warning("Urban Solar scraping échoué, utilisation des données connues")
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping Urban Solar")

        self.site_read = not errors
        return all_offers

    def _parse_pdf(self, pdf_content: bytes, source_url: str) -> List[OfferData]:
        """Extrait les offres d'une grille particulières Urban Solar.

        Raises:
            ValueError: document, colonnes, prix ou date illisibles — source en
                erreur, `site_read` reste faux (MED-165).
        """
        with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
            if not pdf.pages:
                raise ValueError("grille Urban Solar : PDF sans page")
            page = pdf.pages[0]
            text = page.extract_text() or ""
            words = page.extract_words()
            lines = page.lines

        kind = _identifier(text)
        valid_from = _date_vigueur(text)
        cols = _LAYOUTS[kind]
        lignes = _puissances(words, cols["power"])
        offres: List[OfferData] = []

        if kind == "smb":
            # Option BASE : abonnement et prix obligatoires pour chaque puissance.
            abos = _abos_par_puissance(words, cols["abo_ttc_base"], lignes)
            manquants = [p for p, _ in lignes if p not in abos]
            if manquants:
                raise ValueError(f"grille Urban Solar SMB : abonnements illisibles {manquants}")
            base = _prix_kwh_colonne(lines, words, cols["energy_base"], lignes)
            for puissance, _ in lignes:
                offres.append(
                    _offre("smb_base", puissance, abos[puissance], valid_from,
                           source_url, base=base[puissance])
                )

            # Option HP/HC : le 3 kVA n'est pas publié (pas d'abonnement) ; tout
            # autre puissance sans abonnement est une lecture ratée.
            abos_h = _abos_par_puissance(words, cols["abo_ttc_hphc"], lignes)
            manquants = [p for p, _ in lignes if p != 3 and p not in abos_h]
            if manquants:
                raise ValueError(
                    f"grille Urban Solar SMB HP/HC : abonnements illisibles {manquants}"
                )
            hp = _prix_kwh_colonne(lines, words, cols["energy_hp"], lignes)
            hc = _prix_kwh_colonne(lines, words, cols["energy_hc"], lignes)
            for puissance, _ in lignes:
                if puissance not in abos_h:
                    continue
                offres.append(
                    _offre("smb_hphc", puissance, abos_h[puissance], valid_from,
                           source_url, hp=hp[puissance], hc=hc[puissance])
                )

        elif kind == "bv_base":
            abos = _abos_par_puissance(words, cols["abo_ttc"], lignes)
            manquants = [p for p, _ in lignes if p not in abos]
            if manquants:
                raise ValueError(
                    f"grille Urban Solar BV Base : abonnements illisibles {manquants}"
                )
            # Deux cellules d'énergie : {3, 6} kVA d'un côté, {9 → 36} de l'autre.
            base = _prix_kwh_colonne(lines, words, cols["energy"], lignes)
            for puissance, _ in lignes:
                offres.append(
                    _offre("bv_base", puissance, abos[puissance], valid_from,
                           source_url, base=base[puissance])
                )

        else:  # bv_hphc
            abos = _abos_par_puissance(words, cols["abo_ttc"], lignes)
            manquants = [p for p, _ in lignes if p != 3 and p not in abos]
            if manquants:
                raise ValueError(
                    f"grille Urban Solar BV HP/HC : abonnements illisibles {manquants}"
                )
            hp = _prix_kwh_colonne(lines, words, cols["energy_hp"], lignes)
            hc = _prix_kwh_colonne(lines, words, cols["energy_hc"], lignes)
            for puissance, _ in lignes:
                if puissance not in abos:
                    continue
                offres.append(
                    _offre("bv_hphc", puissance, abos[puissance], valid_from,
                           source_url, hp=hp[puissance], hc=hc[puissance])
                )

        if not offres:
            raise ValueError("grille Urban Solar : aucune ligne lisible")
        return offres

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Repli : grille connue au 01/08/2026 (3 kVA, SMB BASE, TTC)."""
        return [
            OfferData(
                name=OFFER_INFO["smb_base"]["name"],
                offer_type="BASE",
                description=f"{OFFER_INFO['smb_base']['description']} - 3 kVA",
                subscription_price=12.17,
                base_price=0.2180,
                power_kva=3,
                valid_from=datetime(2026, 8, 1, tzinfo=UTC),
                offer_url=SMB_BASE_URL,
            )
        ]
