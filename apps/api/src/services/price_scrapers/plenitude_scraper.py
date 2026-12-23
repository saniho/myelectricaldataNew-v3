"""Plenitude (Eni) : les deux grilles PDF officielles « prix fixe tout compris ».

Sources (les deux PDFs publics d'eniplenitude.fr, HTTP 200) :

- ``offre-pleniweb_1an_elec.pdf`` : offre en ligne **Pleniweb 1 an** ;
- ``offre-plenifix_1an_elec.pdf`` : offre souscrite **Plenifix 1 an**.

Chaque grille publie, pour chaque puissance, **une seule ligne de 10 nombres** (ou 4 quand
l'option HP/HC n'est pas publiée à cette puissance) :

``puissance abo_HT abo_TTC base_HT base_TTC aboHC_HT aboHC_TTC HP_HT HP_TTC HC_HT HC_TTC``

Les prix sont ceux d'une offre « à prix fixe tout compris » (les mots de Plenitude) :
abonnement annuel HT/TTC et kWh HT/TTC, fourniture **et** acheminement compris — la base
publie donc l'abonnement converti en €/mois TTC et l'énergie en €/kWh TTC, sans addition
supplémentaire (contrairement à Happ-e, dont les PDFs séparent fourniture et TURPE CU4).

- ``subscription_price`` = abonnement annuel TTC / 12 → **EUR/mois TTC** ;
- ``base_price`` = prix kWh Base TTC, ``hp_price``/``hc_price`` = prix HP/HC TTC.

Résultat au 23/12/2026 : Pleniweb 1 an (9 BASE + 9 HC_HP) et Plenifix 1 an (9 BASE +
8 HC_HP — le 3 kVA n'a pas de colonne HP/HC dans la fiche), abonnements 14,53 → 56,81
EUR/mois.

Une ligne illisible, une puissance manquante ou une date de grille absente lève
``ValueError`` → la source est comptée en erreur et ``site_read`` reste faux (MED-165) :
le repli sur les données connues ne prouve rien du site et ne ferme aucune ligne.
"""
import io
import re
from datetime import UTC, datetime
from typing import Dict, List

import httpx
import pdfplumber

from .base import BasePriceScraper, OfferData, run_sync_in_thread

# Puissances publiées par les deux grilles.
POWERS = (3, 6, 9, 12, 15, 18, 24, 30, 36)

# Offre identifiée par son URL (le mot « pleniweb » / « plenifix » y figure).
OFFERS = {
    "pleniweb": {
        "name": "Pleniweb 1 an",
        "description": "Plenitude - Offre en ligne 1 an",
    },
    "plenifix": {
        "name": "Plenifix 1 an",
        "description": "Plenitude - Offre Plenifix 1 an",
    },
}

# Ligne de tableau « 3 kVA 134,64 174,36 0,12249 0,18373 … ».
_ROW = re.compile(r"^(\d{1,2})\s+kVA\s+(.+)$", re.M)
# Nombre français, séparateur de millaires accepté (« 1 234,56 »).
_NB = re.compile(r"\d+(?:\s\d{3})*,\d{2,5}")
# Titre du document : « Offre de fourniture d'électricité Pleniweb 1 an ».
_TITRE = re.compile(r"Offre de fourniture d'électricité\s+Pleni(web|fix)", re.I)
# Début de fenêtre de souscription : « souscription du 01/10/2026 au … ».
_DATE = re.compile(r"souscription du (\d{1,2})/(\d{1,2})/(\d{4})", re.I)

# Rapports HT → TTC attendus : abonnement (TVA 20 % + taxes fixes) et énergie (CSPE,
# contribution aux charges de service public, TVA).
_RAPPORT_ABONNEMENT = (1.2, 1.5)
_RAPPORT_ENERGIE = (1.35, 1.7)


def _nb(texte: str) -> float:
    """Nombre français « 1 234,56 » → 1234.56."""
    return float(texte.replace(" ", "").replace(",", "."))


def _controle(ht: float, ttc: float, libelle: str, borne: tuple[float, float]) -> None:
    """Le TTC doit être supérieur à l'HT et dans la bande de taxes attendue."""
    bas, haut = borne
    if not 0 < ht < ttc or not bas <= ttc / ht <= haut:
        raise ValueError(f"{libelle} : rapport HT/TTC inattendu ({ht} → {ttc})")


def _lit_date(page: str) -> datetime:
    """Fenêtre de souscription du document → `valid_from` (début, en UTC)."""
    match = _DATE.search(page)
    if not match:
        raise ValueError("date de grille illisible")
    jour, mois, annee = (int(valeur) for valeur in match.groups())
    return datetime(annee, mois, jour, tzinfo=UTC)


def _lignes(page: str) -> Dict[int, List[float]]:
    """Tableau tarifaire : puissance → valeurs de la ligne (4 ou 10)."""
    lignes: Dict[int, List[float]] = {}
    for puissance, reste in _ROW.findall(page):
        valeurs = [_nb(valeur) for valeur in _NB.findall(reste)]
        if valeurs:
            lignes[int(puissance)] = valeurs
    return lignes


class PlenitudePriceScraper(BasePriceScraper):
    """Grilles officielles Plenitude (Pleniweb 1 an et Plenifix 1 an)."""

    PLIENWEB_1AN_URL = (
        "https://www.eniplenitude.fr/content/dam/plenitude-fr/documents/pages-offres/"
        "offre-pleniweb/offre-pleniweb_1an_elec.pdf"
    )
    PLINFIX_1AN_URL = (
        "https://www.eniplenitude.fr/content/dam/plenitude-fr/documents/pages-offres/"
        "offre-plenifix-1-an/offre-plenifix_1an_elec.pdf"
    )

    # Données connues (grille Pleniweb en vigueur au 01/10/2026) : repli si les deux PDF
    # sont injoignables. `site_read` reste faux sur ce chemin — un repli ne prouve rien.
    FALLBACK_SUBSCRIPTION = 14.53  # 3 kVA, 174,36 EUR/an / 12 EUR/mois TTC
    FALLBACK_BASE_PRICE = 0.18373

    def __init__(self, scraper_urls: list[str] | None = None):
        super().__init__("Plenitude")
        self.scraper_urls = scraper_urls or [self.PLIENWEB_1AN_URL, self.PLINFIX_1AN_URL]
        # Sources non lues (HTTP ≠ 200, page illisible) : `site_read` en découle.
        self.errors: List[str] = []

    async def fetch_offers(self) -> List[OfferData]:
        errors: List[str] = []
        # Les deux documents nomment leurs offres différemment : clé par sécurité.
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
            # Repli : `site_read` reste faux, aucune ligne n'est fermée sur ce passage.
            self.logger.warning("Plenitude scraping échoué, utilisation des données connues")
            fallback_offers = self._get_fallback_offers()
            if fallback_offers:
                self.used_fallback = True
                return fallback_offers
            raise Exception("Échec complet du scraping Plenitude")

        # Une source introuvable ou illisible empêche de conclure sur l'absence d'une
        # ligne (MED-165) : `site_read` ne devient vrai qu'avec toutes les sources lues.
        self.site_read = not errors
        return all_offers

    def _parse_pdf(self, pdf_content: bytes, source_url: str) -> List[OfferData]:
        """Extrait les grilles BASE et HC_HP d'une grille tarifaire Plenitude.

        Raises:
            ValueError: structure de tableau inattendue — la source est comptée en erreur.
        """
        with pdfplumber.open(io.BytesIO(pdf_content)) as pdf:
            page = "\n".join(ligne.extract_text() or "" for ligne in pdf.pages)

        # L'offre se déduit du titre du document, pas de l'URL : un lien personnalisé en
        # base ne peut pas faire passer une grille pour une autre offre.
        titre = _TITRE.search(page)
        if not titre:
            raise ValueError(f"titre d'offre introuvable ({source_url})")
        offre = OFFERS[f"pleni{titre.group(1).lower()}"]

        valid_from = _lit_date(page)
        lignes = _lignes(page)

        manquantes = [puissance for puissance in POWERS if puissance not in lignes]
        if manquantes:
            raise ValueError(f"{offre['name']} : puissances illisibles {manquantes}")

        offers: List[OfferData] = []
        for puissance in POWERS:
            valeurs = lignes[puissance]
            if len(valeurs) not in (4, 10):
                raise ValueError(
                    f"{offre['name']} {puissance} kVA : {len(valeurs)} valeurs au lieu de 4 ou 10"
                )

            abo_ht, abo_ttc, base_ht, base_ttc = valeurs[:4]
            _controle(abo_ht, abo_ttc, f"{offre['name']} {puissance} kVA abonnement",
                      _RAPPORT_ABONNEMENT)
            _controle(base_ht, base_ttc, f"{offre['name']} {puissance} kVA base",
                      _RAPPORT_ENERGIE)
            abonnement = round(abo_ttc / 12, 2)
            if not 5 <= abonnement <= 100:
                raise ValueError(f"{offre['name']} {puissance} kVA : abonnement hors borne")

            offers.append(
                OfferData(
                    name=offre["name"],
                    offer_type="BASE",
                    description=f"{offre['description']} - Option Base - {puissance} kVA",
                    subscription_price=abonnement,
                    base_price=base_ttc,
                    power_kva=puissance,
                    valid_from=valid_from,
                    offer_url=source_url,
                )
            )

            if len(valeurs) == 4:
                # Pas de colonne HP/HC à cette puissance (Plenifix 3 kVA) : ni prix, ni
                # grille HC_HP — l'absence est publiée, pas supposée.
                continue

            abo_hc_ht, abo_hc_ttc, hp_ht, hp_ttc, hc_ht, hc_ttc = valeurs[4:]
            _controle(abo_hc_ht, abo_hc_ttc, f"{offre['name']} {puissance} kVA abo HP/HC",
                      _RAPPORT_ABONNEMENT)
            _controle(hp_ht, hp_ttc, f"{offre['name']} {puissance} kVA HP",
                      _RAPPORT_ENERGIE)
            _controle(hc_ht, hc_ttc, f"{offre['name']} {puissance} kVA HC",
                      _RAPPORT_ENERGIE)

            offers.append(
                OfferData(
                    name=offre["name"],
                    offer_type="HC_HP",
                    description=(
                        f"{offre['description']} - Heures Pleines/Heures Creuses - "
                        f"{puissance} kVA"
                    ),
                    subscription_price=round(abo_hc_ttc / 12, 2),
                    hp_price=hp_ttc,
                    hc_price=hc_ttc,
                    power_kva=puissance,
                    valid_from=valid_from,
                    offer_url=source_url,
                )
            )

        return offers

    def _get_fallback_offers(self) -> List[OfferData] | None:
        """Repli : grille connue (Pleniweb 1 an, 3 kVA, en vigueur au 01/10/2026)."""
        return [
            OfferData(
                name="Pleniweb 1 an",
                offer_type="BASE",
                description="Plenitude - Offre en ligne 1 an - Option Base",
                subscription_price=self.FALLBACK_SUBSCRIPTION,
                base_price=self.FALLBACK_BASE_PRICE,
                power_kva=3,
                valid_from=datetime(2026, 10, 1, tzinfo=UTC),
                offer_url=self.PLIENWEB_1AN_URL,
            )
        ]
