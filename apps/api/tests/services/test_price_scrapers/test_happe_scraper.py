"""Happ-e : les deux grilles PDF officielles sont lues sans repli (issue #1, phase 4).

Les échantillons sont les documents publics d'happ-e.fr : la grille tarifaire de l'offre
« Électricité happ-e 1 an » et la fiche descriptive standardisée, qui publient la même
grille (fourniture + acheminement TURPE CU4). Le test vérifie le découpage des sections,
l'addition de l'acheminement à l'abonnement et le refus de conclure (``site_read``) quand
une source manque (MED-165).
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.services.price_scrapers import happe_scraper
from src.services.price_scrapers.happe_scraper import HappEPriceScraper

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "happe"

GRILLE = FIXTURES / "happe_grille.pdf"
FICHE = FIXTURES / "happe_fiche.pdf"

# Abonnements « tout compris » mensuels TTC relevés pour les 9 puissances (fourniture
# 44,35 EUR/an + part fixe CU4, divisé par 12) : identiques à ceux de Selectra.
ABOS_BASE = [11.87, 15.46, 19.06, 22.65, 26.25, 29.84, 37.03, 44.22, 51.41]
POWERS_BASE = [3, 6, 9, 12, 15, 18, 24, 30, 36]
POWERS_HC_HP = [6, 9, 12, 15, 18, 24, 30, 36]


class _Reponse:
    def __init__(self, status: int, content: bytes = b""):
        self.status_code = status
        self.content = content


def _client_faux(
    statuses: dict[str, int] | None = None,
    en_tetes: list | None = None,
):
    """Client httpx factice qui sert les deux PDFs, défaut HTTP 200."""
    statuses = statuses or {}

    class _Client:
        def __init__(self, *args, **kwargs):
            if en_tetes is not None:
                en_tetes.append(kwargs.get("headers"))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _Reponse:
            code = statuses.get(url, 200)
            if code != 200:
                return _Reponse(code)
            if url == HappEPriceScraper.FIXE_1AN_URL:
                return _Reponse(200, FICHE.read_bytes())
            if url == HappEPriceScraper.GRILLE_URL:
                return _Reponse(200, GRILLE.read_bytes())
            return _Reponse(404)

    return _Client


def _parse(fichier: Path) -> list:
    return HappEPriceScraper()._parse_pdf(fichier.read_bytes(), fichier.name)


def _par_type(offers: list, offer_type: str) -> list:
    return sorted(
        (o for o in offers if o.offer_type == offer_type), key=lambda o: o.power_kva
    )


def test_grille_comptage_simple_lue_entierement():
    """Comptage simple : 9 puissances, abonnement tout compris mensuel, prix TTC."""
    base = _par_type(_parse(GRILLE), "BASE")

    assert [o.power_kva for o in base] == POWERS_BASE
    assert [o.subscription_price for o in base] == ABOS_BASE
    assert {o.base_price for o in base} == {0.28252}
    assert all(o.hp_price is None and o.hc_price is None for o in base)
    assert {o.valid_from for o in base} == {datetime(2026, 12, 1, tzinfo=UTC)}
    assert {o.name for o in base} == {"Électricité happ-e 1 an"}


def test_grille_heures_pleines_creuses_lue_entierement():
    """Heures pleines/creuses : 8 puissances (3 kVA non publié), prix HP et HC."""
    hc_hp = _par_type(_parse(GRILLE), "HC_HP")

    assert [o.power_kva for o in hc_hp] == POWERS_HC_HP
    # Même abonnement que l'option Base : seule l'énergie change (sélecteur Selectra).
    assert [o.subscription_price for o in hc_hp] == ABOS_BASE[1:]
    assert {o.hp_price for o in hc_hp} == {0.29029}
    assert {o.hc_price for o in hc_hp} == {0.24318}
    assert all(o.base_price is None for o in hc_hp)


def test_les_deux_pdf_produisent_la_meme_grille():
    """La fiche descriptive porte la même grille que l'annexe : déduplication exigée."""
    grille = _parse(GRILLE)
    fiche = _parse(FICHE)

    def _cles(offers):
        return sorted((o.name, o.offer_type, o.power_kva) for o in offers)

    assert _cles(grille) == _cles(fiche)
    assert [o.subscription_price for o in _par_type(fiche, "BASE")] == ABOS_BASE
    assert {o.base_price for o in _par_type(fiche, "BASE")} == {0.28252}


def test_abonnement_ajoute_acheminement_cu4():
    """Abonnement = (fourniture 44,35 EUR/an + part fixe CU4) / 12, en EUR/mois TTC."""
    # 3 kVA : (44,35 + 98,05) / 12 = 11,87 — 36 kVA : (44,35 + 572,58) / 12 = 51,41.
    assert round((44.35 + 98.05) / 12, 2) == 11.87
    assert round((44.35 + 572.58) / 12, 2) == 51.41


def test_prix_kwh_ajoute_la_part_variable_cu4():
    """Prix kWh = fourniture + acheminement pondéré par la saison haute (151/365)."""
    poids = happe_scraper.SAISON_HAUTE_JOURS / happe_scraper.ANNEE_JOURS

    base = 0.23216 + poids * 0.09264 + (1 - poids) * 0.02052
    hp = 0.23993 + poids * 0.09264 + (1 - poids) * 0.02052
    hc = 0.21443 + poids * 0.04908 + (1 - poids) * 0.01440

    assert round(base, 5) == 0.28252
    assert round(hp, 5) == 0.29029
    assert round(hc, 5) == 0.24318


@pytest.mark.asyncio
async def test_fetch_offers_lit_les_deux_sources(monkeypatch):
    """Les deux PDFs lus : 17 grilles dédupliquées, aucune erreur, `site_read` vrai."""
    monkeypatch.setattr(happe_scraper.httpx, "AsyncClient", _client_faux())
    scraper = HappEPriceScraper()
    offers = await scraper.fetch_offers()

    # 9 BASE + 8 HC_HP : les deux documents ne doublonnent pas.
    assert len(offers) == 17
    assert scraper.site_read is True
    assert scraper.errors == []
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_un_profil_de_navigateur_accompagne_les_requetes(monkeypatch):
    """happ-e répond HTTP 403 sans profil de navigateur : l'en-tête est obligatoire."""
    en_tetes: list = []
    monkeypatch.setattr(
        happe_scraper.httpx, "AsyncClient", _client_faux(en_tetes=en_tetes)
    )
    await HappEPriceScraper().fetch_offers()

    assert en_tetes and en_tetes[0]["User-Agent"].startswith("Mozilla/5.0")


@pytest.mark.asyncio
async def test_une_source_absente_ne_conclut_pas(monkeypatch):
    """Une fiche inaccessible : la grille lisible est conservée, sans conclure."""
    statuses = {HappEPriceScraper.FIXE_1AN_URL: 404}
    monkeypatch.setattr(happe_scraper.httpx, "AsyncClient", _client_faux(statuses))
    scraper = HappEPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 17
    assert scraper.site_read is False
    assert len(scraper.errors) == 1
    assert "HTTP 404" in scraper.errors[0]


@pytest.mark.asyncio
async def test_un_pdf_invalide_empeche_site_read(monkeypatch):
    """Un corps illisible : la source est en erreur, l'autre reste lue."""
    class _Client(_client_faux()):
        async def get(self, url: str) -> _Reponse:
            if url == HappEPriceScraper.FIXE_1AN_URL:
                return _Reponse(200, b"ce n'est pas un PDF")
            return await super().get(url)

    monkeypatch.setattr(happe_scraper.httpx, "AsyncClient", _Client)
    scraper = HappEPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 17
    assert scraper.site_read is False
    assert len(scraper.errors) == 1


@pytest.mark.asyncio
async def test_repli_quand_les_deux_sources_tombent(monkeypatch):
    """Repli sur la grille connue : `site_read` reste faux, rien n'est conclu."""
    statuses = {
        HappEPriceScraper.FIXE_1AN_URL: 500,
        HappEPriceScraper.GRILLE_URL: 500,
    }
    monkeypatch.setattr(happe_scraper.httpx, "AsyncClient", _client_faux(statuses))
    scraper = HappEPriceScraper()
    offers = await scraper.fetch_offers()

    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert len(scraper.errors) == 2
    assert len(offers) == 1
    assert offers[0].subscription_price == pytest.approx(11.87)
    assert offers[0].base_price == pytest.approx(0.28252)
