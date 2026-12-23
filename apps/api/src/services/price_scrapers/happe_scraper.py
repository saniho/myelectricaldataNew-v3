"""Happ-e : les deux grilles PDF officielles de l'offre « Électricité happ-e 1 an ».

Sources (toutes deux HTTP 200 avec un profil de navigateur, et portant la même grille) :

- ``grille_tarifaire.pdf`` : annexe prix de l'offre (page « Offre Électricité happ-e 1 an ») ;
- ``fiche_descriptive_offre_électricité_fixe_happ-e.pdf`` : fiche standardisée, page
  « Grille tarifaire en vigueur ».

Chaque document publie **deux parts** distinctes du prix payé par le client :

1. la **fourniture** — abonnement annuel HTT/TTC identique pour toutes les puissances et
   prix du kWh HTT/TTC (comptage simple, puis heures pleines / heures creuses) ;
2. l'**acheminement TURPE - courte utilisation à 4 plages temporelles (CU4)** — part fixe
   annuelle par puissance et part variable par kWh (HPH, HCH, HPB, HCB ; saison haute =
   novembre→mars par défaut, rappelé en annexe).

Tous les particuliers Linky sont facturés en CU4, **y compris en option Base** : les FTA
non saisonnalisées (CU, MUDT) ont disparu au 01/08/2024 pour les compteurs communicants
(délibération CRE 2024-42). C'est aussi la forme « tout compris » que la base publie pour
les autres fournisseurs — Urban Solar écrit « Inclus dans l'abonnement : part fixe
d'acheminement », LLUM « les prix incluent la fourniture et l'acheminement », Alpiq et
Ekwateur reprennent les abonnements du TRV, qui embarquent le TURPE. Le scraper additionne
donc les deux parts lues dans le PDF :

- ``subscription_price`` = (fourniture TTC + part fixe CU4 TTC) / 12 → **EUR/mois TTC** ;
- part variable CU4 : moyenne pondérée par la durée de la saison haute (151 jours sur 365,
  novembre→mars) — les classes HPH/HPB servent une offre Base, toutes ses heures étant des
  « heures pleines ».

Résultat au 01/12/2026 : abonnement 3 kVA 11,87 EUR/mois (142,40 EUR/an), identique à
celui que Selectra publie pour les 9 puissances (11,87 → 51,41), et 0,28252 EUR/kWh en
Base contre 0,2845 chez Selectra (écart de 0,7 % : poids de saison 151/365 ici, ~161/365
chez le comparateur).

Les grilles **ne sont pas** les prix d'un site tiers : tout provient des deux PDFs
officiels. Une page tableau absente, une puissance non lisible ou une date de vigueur
illisible lève ``ValueError`` → la source est comptée en erreur et ``site_read`` reste
faux (MED-165 : une lecture incomplète ne prouve rien sur l'absence d'une ligne).
"""
import io
import re
from datetime import UTC, datetime
from typing import Dict, List, Tuple

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

# Nom commercial de l'offre (MED-22 : la puissance reste dans `power_kva`).
OFFER_NAME = "Électricité happ-e 1 an"

# Puissances publiées : comptage simple 3-36 kVA, heures pleines/creuses 6-36 kVA.
POWERS_BASE = (3, 6, 9, 12, 15, 18, 24, 30, 36)
POWERS_HC_HP = (6, 9, 12, 15, 18, 24, 30, 36)

# Saison haute par défaut (novembre→mars), rappelée en annexe des grilles TURPE.
SAISON_HAUTE_JOURS = 151
ANNEE_JOURS = 365

# happ-e refuse les requêtes sans profil de navigateur (HTTP 403 sur le CDN) : le scraper
# s'identifie comme un navigateur, ce qui suffit à lire les deux PDFs hébergés sur
# `happ-e.fr` (les mêmes fichiers sont aussi servis par `particuliers.engie.fr`).
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9",
}

# Ligne de tableau « puissance abonnement_HT abonnement_TTC ».
_ROW = re.compile(r"^(\d{1,2})\s+(\d{1,3},\d{2})\s+(\d{1,3},\d{2})", re.M)
# Début de ligne numérique : sert à repérer les puissances, y compris sur une ligne
# de rangée coupée (« 36 44,35 » puis « 36,96 » dans la fiche descriptive).
_POWER_LINE = re.compile(r"^(\d{1,2})(?:\s|$)", re.M)
# Prix d'énergie à 5 décimales (format « 0,16285 »).
_DEC5 = re.compile(r"\b\d+,\d{5}\b")

_MONTHS = {
    "janvier": 1,
    "février": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "août": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "décembre": 12,
}


def _nb(texte: str) -> float:
    """Nombre français « 1 234,56 » → 1234.56."""
    return float(texte.replace(",", "."))


def _trouve(texte: str, marqueurs) -> int | None:
    """Index du premier marqueur présent (insensible à la casse), ``None`` sinon."""
    bas = texte.lower()
    for marqueur in marqueurs:
        index = bas.find(marqueur.lower())
        if index >= 0:
            return index
    return None


def _section(texte: str, debuts, fins) -> str | None:
    """Tranche de texte entre un marqueur de début et un marqueur de fin."""
    debut = _trouve(texte, debuts)
    if debut is None:
        return None
    reste = texte[debut:]
    fin = _trouve(reste[1:], fins) if fins else None
    return reste[: fin + 1] if fin is not None else reste


def _uniques(valeurs: List[float]) -> List[float]:
    """Valeurs distinctes, dans l'ordre du document (les cellules fusionnées se répètent)."""
    sortie: List[float] = []
    for valeur in valeurs:
        if valeur not in sortie:
            sortie.append(valeur)
    return sortie


def _lignes(texte: str) -> Dict[int, Tuple[float, float]]:
    """Rangées « puissance → (abonnement HT, abonnement TTC) » d'une section.

    Le TTC est toujours supérieur à l'HTT : une rangée dont les deux colonnes sont
    inversées ou coupées sur deux lignes (« 36 44,35 » puis « 36,96 » dans la fiche
    descriptive) est remise dans le bon ordre.
    """
    lignes: Dict[int, Tuple[float, float]] = {}
    for puissance, premier, second in _ROW.findall(texte):
        ht, ttc = sorted((_nb(premier), _nb(second)))
        if not 0 < ht < ttc < 5000:
            raise ValueError(f"abonnement {puissance} kVA hors bornes ({ht} → {ttc})")
        lignes[int(puissance)] = (ht, ttc)
    return lignes


def _controle_ttc(ht: float, ttc: float, libelle: str, borne: Tuple[float, float]) -> None:
    """Le TTC doit être supérieur à l'HT et dans la bande de taxes attendue."""
    bas, haut = borne
    if not 0 < ht < ttc or not bas <= ttc / ht <= haut:
        raise ValueError(f"{libelle} : rapport HT/TTC inattendu ({ht} → {ttc})")


def _page_offre(textes: List[str]) -> str:
    """Page portant la grille tarifaire de l'offre (les deux PDFs en ont une seule).

    Les marqueurs réunis excluent la page de l'option VERTELEC+ (« en €/Mois », sans
    « Prix en €/kWh ») et les pages TURPE (sans « comptage simple »).
    """
    for texte in textes:
        bas = texte.lower()
        if (
            "comptage simple" in bas
            and "comptage heures pleines" in bas
            and "prix en €/kwh" in bas
        ):
            return texte
    raise ValueError("page « grille tarifaire » introuvable")


def _lit_option(page: str, offer_type: str) -> Dict:
    """Lit une option (comptage simple ou heures pleines/creuses) de la grille de l'offre.

    Les prix d'énergie sont dans des cellules fusionnées : une seule ligne du tableau les
    porte, les autres lignes ne montrent que l'abonnement. Les valeurs distinctes sont
    donc relevées sur la section entière, dans l'ordre du document.
    """
    if offer_type == "BASE":
        section = _section(page, ("comptage simple",), ("comptage heures pleines",))
        attendues = POWERS_BASE
    else:
        section = _section(
            page,
            ("comptage heures pleines",),
            ("grille acheminement", "acheminement", "choisir happ-e"),
        )
        attendues = POWERS_HC_HP
    if not section:
        raise ValueError(f"{offer_type} : section introuvable")

    lues = {int(valeur) for valeur in _POWER_LINE.findall(section)}
    manquantes = [puissance for puissance in attendues if puissance not in lues]
    if manquantes:
        raise ValueError(f"{offer_type} : puissances illisibles {manquantes}")

    abonnements = _lignes(section)
    distincts = set(abonnements.values())
    if len(distincts) == 1:
        # Abonnement plat (cas des deux PDFs actuels) : une rangée coupée (« 36 44,35 »
        # puis « 36,96 ») ne gêne pas, la valeur est reprise pour toutes les puissances.
        abonnement = distincts.pop()
        par_puissance = {puissance: abonnement for puissance in attendues}
    elif all(puissance in abonnements for puissance in attendues):
        par_puissance = {puissance: abonnements[puissance] for puissance in attendues}
    else:
        raise ValueError(f"{offer_type} : abonnement illisible")

    prix = _uniques([_nb(valeur) for valeur in _DEC5.findall(section)])
    if offer_type == "BASE":
        if len(prix) != 2:
            raise ValueError(f"{offer_type} : {len(prix)} prix kWh au lieu de 2")
        base_ht, base_ttc = prix
        _controle_ttc(base_ht, base_ttc, offer_type, (1.3, 1.55))
        return {"abonnements": par_puissance, "base": (base_ht, base_ttc)}

    if len(prix) != 4:
        raise ValueError(f"{offer_type} : {len(prix)} prix kWh au lieu de 4")
    hp_ht, hp_ttc, hc_ht, hc_ttc = prix
    _controle_ttc(hp_ht, hp_ttc, f"{offer_type} HP", (1.3, 1.55))
    _controle_ttc(hc_ht, hc_ttc, f"{offer_type} HC", (1.3, 1.55))
    return {"abonnements": par_puissance, "hp": (hp_ht, hp_ttc), "hc": (hc_ht, hc_ttc)}


def _lit_cu4(textes: List[str]) -> Dict:
    """Lit la grille TURPE « courte utilisation à 4 plages temporelles » (CU4).

    Section présente sur la page qui porte aussi « sans différenciation temporelle »
    (la grille héritée CU, réservée aux compteurs non communicants). Les 8 prix sont
    colonne par colonne : HPH, HCH, HPB, HCB, chacune en HTT puis TTC.
    """
    for texte in textes:
        # « DIFFERENCIATION » est publié sans accent dans les deux PDFs ; la variante
        # accentuée est acceptée au cas où la mise en page changerait.
        if _trouve(
            texte, ("sans différenciation temporelle", "sans differenciation temporelle")
        ) is None:
            continue
        section = _section(
            texte,
            ("4 plages temporelles",),
            (
                "moyenne utilisation",
                "2 plages temporelles",
                "choisir happ-e",
                "prix hors évolution",
            ),
        )
        if not section:
            raise ValueError("TURPE CU4 : section introuvable")

        abonnements = _lignes(section)
        manquantes = [puissance for puissance in POWERS_BASE if puissance not in abonnements]
        if manquantes:
            raise ValueError(f"TURPE CU4 : puissances illisibles {manquantes}")

        prix = [_nb(valeur) for valeur in _DEC5.findall(section)]
        if len(prix) != 8:
            raise ValueError(f"TURPE CU4 : {len(prix)} prix kWh au lieu de 8")
        paires = [(prix[i], prix[i + 1]) for i in range(0, 8, 2)]
        for ht, ttc in paires:
            _controle_ttc(ht, ttc, "TURPE CU4", (1.1, 1.3))

        hph_ttc, hch_ttc, hpb_ttc, hcb_ttc = (t[1] for t in paires)
        return {
            "abonnements": {p: abonnements[p][1] for p in POWERS_BASE},
            "hph": hph_ttc,
            "hch": hch_ttc,
            "hpb": hpb_ttc,
            "hcb": hcb_ttc,
        }
    raise ValueError("TURPE CU4 : grille introuvable")


def _lit_valid_from(page: str) -> datetime:
    """Date de vigueur de la grille : « au 01/12/2026 » ou « au 1er Décembre 2026 »."""
    match = re.search(r"vigueur au (\d{1,2})/(\d{1,2})/(\d{4})", page, re.I)
    if match:
        jour, mois, annee = (int(valeur) for valeur in match.groups())
        return datetime(annee, mois, jour, tzinfo=UTC)
    match = re.search(r"vigueur au (\d{1,2})(?:er)?\s+([A-Za-zÀ-ÿ]+)\s+(\d{4})", page, re.I)
    if match:
        mois = _MONTHS.get(match.group(2).lower())
        if mois:
            return datetime(int(match.group(3)), mois, int(match.group(1)), tzinfo=UTC)
    raise ValueError("date de vigueur illisible")


def _pondere(haut: float, bas: float) -> float:
    """Part variable CU4 en moyenne annuelle (saison haute = novembre→mars)."""
    poids = SAISON_HAUTE_JOURS / ANNEE_JOURS
    return poids * haut + (1 - poids) * bas


class HappEPriceScraper(BasePriceScraper):
    """Grilles officielles happ-e, lues dans les deux PDFs du fournisseur."""

    FIXE_1AN_URL = "https://happ-e.fr/content/dam/happe-public/pdf/fiche_descriptive_offre_électricité_fixe_happ-e.pdf"
    GRILLE_URL = "https://happ-e.fr/content/dam/happe-public/pdf/grille_tarifaire.pdf"

    # Données connues (annexe prix en vigueur au 01/12/2026) : repli si les deux PDF sont
    # injoignables. `site_read` reste faux sur ce chemin — un repli ne prouve rien du site.
    FALLBACK_SUBSCRIPTION = 11.87  # 3 kVA, (44,35 + 98,05) / 12 EUR/mois TTC
    FALLBACK_BASE_PRICE = 0.28252  # 0,23216 fourniture + 0,05036 acheminement CU4

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Happ-e")
        self.scraper_urls = scraper_urls or [self.FIXE_1AN_URL, self.GRILLE_URL]
        # Sources non lues (HTTP ≠ 200, page illisible) : `site_read` en découle.
        self.errors: List[str] = []

    async def fetch_offers(self) -> List[OfferData]:
        errors: List[str] = []
        # Les deux PDFs publient la même grille : une seule entrée par (nom, type, puissance).
        par_cle: Dict[Tuple[str, str, int], OfferData] = {}

        async with httpx.AsyncClient(
            timeout=30.0, headers=BROWSER_HEADERS, follow_redirects=True
        ) as client:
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
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            self.logger.warning("Happ-e scraping échoué, utilisation des données connues")
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping Happ-e")

        # Une source introuvable ou illisible empêche de conclure sur l'absence d'une
        # ligne (MED-165) : `site_read` ne devient vrai qu'avec toutes les sources lues.
        self.site_read = not errors
        return all_offers

    def _parse_pdf(self, pdf_content: bytes, source_url: str) -> List[OfferData]:
        """Extrait les grilles BASE et HC_HP d'un PDF happ-e (fourniture + acheminement CU4).

        Raises:
            ValueError: structure de page inattendue — la source est comptée en erreur.
        """
        with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
            textes = [page.extract_text() or "" for page in pdf.pages]

        page = _page_offre(textes)
        valid_from = _lit_valid_from(page)
        base = _lit_option(page, "BASE")
        hchp = _lit_option(page, "HC_HP")
        cu4 = _lit_cu4(textes)

        # Part variable CU4 : HPH/HPB servent le comptage simple comme l'offre HP/HC
        # (toutes les heures d'une offre Base sont des « heures pleines »).
        achemin = _pondere(cu4["hph"], cu4["hpb"])
        achemin_hc = _pondere(cu4["hch"], cu4["hcb"])

        def _abonnement(offre: Dict, puissance: int) -> float:
            """Abonnement mensuel TTC = (fourniture TTC + part fixe CU4 TTC) / 12."""
            fourniture = offre["abonnements"][puissance][1]
            return round((fourniture + cu4["abonnements"][puissance]) / 12, 2)

        offers: List[OfferData] = []
        for puissance in POWERS_BASE:
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="BASE",
                    description=f"Offre Happ-e Électricité 1 an - Option Base - {puissance} kVA",
                    subscription_price=_abonnement(base, puissance),
                    base_price=round(base["base"][1] + achemin, 5),
                    power_kva=puissance,
                    valid_from=valid_from,
                    offer_url=source_url,
                )
            )

        for puissance in POWERS_HC_HP:
            offers.append(
                OfferData(
                    name=OFFER_NAME,
                    offer_type="HC_HP",
                    description=(
                        "Offre Happ-e Électricité 1 an - Heures Pleines/Heures Creuses "
                        f"- {puissance} kVA"
                    ),
                    subscription_price=_abonnement(hchp, puissance),
                    hp_price=round(hchp["hp"][1] + achemin, 5),
                    hc_price=round(hchp["hc"][1] + achemin_hc, 5),
                    power_kva=puissance,
                    valid_from=valid_from,
                    offer_url=source_url,
                )
            )

        if not offers:
            raise ValueError("aucune grille lisible")
        return offers

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Repli : grille connue au 01/12/2026 (fourniture + acheminement CU4, 3 kVA)."""
        return [
            OfferData(
                name=OFFER_NAME,
                offer_type="BASE",
                description="Offre Happ-e Électricité 1 an - Option Base",
                subscription_price=self.FALLBACK_SUBSCRIPTION,
                base_price=self.FALLBACK_BASE_PRICE,
                power_kva=3,
                valid_from=datetime(2026, 12, 1, tzinfo=UTC),
                offer_url=self.GRILLE_URL,
            )
        ]
