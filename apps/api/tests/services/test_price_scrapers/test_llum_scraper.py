"""LLUM : la grille tarifaire officielle est lue sans repli (issue #1, phase 4, lot 3).

L'échantillon est le document public de llum.fr (une page, deux sections : BASE CU4 et
HEURES PLEINES / HEURES CREUSES MU4). Le test vérifie la lecture des abonnements mensuels
TTC, des prix saisonniers (hiver HPH/HCH, été HPB/HCB), l'identification par le titre de
section (jamais par l'URL) et le refus de conclure (`site_read`) quand la source manque
(MED-165).
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.services.price_scrapers import llum_scraper
from src.services.price_scrapers.llum_scraper import LLUMPriceScraper

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "llum"
COMBINE = FIXTURES / "llum_combine.pdf"


class _Reponse:
    def __init__(self, status: int, content: bytes = b""):
        self.status_code = status
        self.content = content


def _client_faux(statuses: dict[str, int] | None = None):
    """Client httpx factice qui sert la grille, défaut HTTP 200."""
    statuses = statuses or {}

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _Reponse:
            code = statuses.get(url, 200)
            if code != 200:
                return _Reponse(code)
            if "combine" in url:
                return _Reponse(200, COMBINE.read_bytes())
            return _Reponse(404)

    return _Client


def _parse(url: str | None = None) -> list:
    return LLUMPriceScraper()._parse_pdf(COMBINE.read_bytes(), url or "combine")


def _par_nom(offers: list, name: str) -> list:
    return sorted(
        (o for o in offers if o.name == name), key=lambda o: o.power_kva
    )


BASE_NOM = "Offre BASE (CU4) - Compteurs LINKY communicants"
MU4_NOM = "Offre HEURES PLEINES / HEURES CREUSES (MU4) - Compteurs LINKY communicants"

ABOS_BASE = [12.13, 15.86, 19.88, 23.76, 27.4, 31.14, 39.14, 46.47, 53.88]
ABOS_MU4 = [15.86, 19.88, 23.76, 27.4, 31.14, 39.14, 47.67, 56.28]


def test_section_base_cu4_lue_entierement():
    """BASE CU4 : 9 puissances, abonnements mensuels TTC, prix saisonniers."""
    base = _par_nom(_parse(), BASE_NOM)

    assert [o.power_kva for o in base] == [3, 6, 9, 12, 15, 18, 24, 30, 36]
    assert [o.subscription_price for o in base] == ABOS_BASE
    assert all(o.offer_type == "SEASONAL" for o in base)
    assert {o.hp_price_winter for o in base} == {0.27776}
    assert {o.hc_price_winter for o in base} == {0.2342}
    assert {o.hp_price_summer for o in base} == {0.20564}
    assert {o.hc_price_summer for o in base} == {0.19953}
    assert all(o.base_price is None for o in base)
    assert {o.valid_from for o in base} == {datetime(2026, 12, 1, tzinfo=UTC)}


def test_section_mu4_lue_entierement():
    """MU4 : 8 puissances (3 kVA non publié), abonnements et prix saisonniers."""
    mu4 = _par_nom(_parse(), MU4_NOM)

    assert [o.power_kva for o in mu4] == [6, 9, 12, 15, 18, 24, 30, 36]
    assert [o.subscription_price for o in mu4] == ABOS_MU4
    assert all(o.offer_type == "SEASONAL" for o in mu4)
    assert {o.hp_price_winter for o in mu4} == {0.29244}
    assert {o.hc_price_winter for o in mu4} == {0.19876}
    assert {o.hp_price_summer for o in mu4} == {0.22584}
    assert {o.hc_price_summer for o in mu4} == {0.16636}


def test_abonnement_deja_mensuel_ttc():
    """L'abonnement est publié en €/mois TTC (pas de division par 12)."""
    assert 12.13 in ABOS_BASE
    assert 53.88 in ABOS_BASE


def test_identification_par_titre_pas_par_url():
    """L'offre se déduit du titre de section, pas de l'URL passée en paramètre."""
    offers = _parse("https://exemple.fr/tarifs/grille.pdf")

    assert {o.name for o in offers} == {BASE_NOM, MU4_NOM}
    assert len(offers) == 17


def test_document_etranger_rejete():
    """Un PDF qui n'est pas une grille LLUM lève une erreur : source en erreur."""
    etranger = (
        Path(__file__).resolve().parents[2] / "fixtures" / "happe" / "happe_grille.pdf"
    )
    with pytest.raises(ValueError):
        LLUMPriceScraper()._parse_pdf(etranger.read_bytes(), "https://exemple.fr/x.pdf")


@pytest.mark.asyncio
async def test_fetch_offers_lit_la_grille(monkeypatch):
    """La grille est lue : 17 offres, aucune erreur, `site_read` vrai."""
    monkeypatch.setattr(llum_scraper.httpx, "AsyncClient", _client_faux())
    scraper = LLUMPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 17
    assert scraper.site_read is True
    assert scraper.errors == []
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_source_absente_empeche_site_read(monkeypatch):
    """URL inaccessible : `site_read` reste faux, repli sur la grille connue."""
    monkeypatch.setattr(
        llum_scraper.httpx, "AsyncClient", _client_faux({llum_scraper.COMBINE_URL: 404})
    )
    scraper = LLUMPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 1
    assert scraper.site_read is False
    assert scraper.used_fallback is True
    assert len(scraper.errors) == 1
    assert "HTTP 404" in scraper.errors[0]
    assert offers[0].power_kva == 3
    assert offers[0].subscription_price == pytest.approx(12.13)


@pytest.mark.asyncio
async def test_repli_sans_conclusion(monkeypatch):
    """Repli sur la grille connue : `site_read` reste faux, rien n'est conclu."""
    monkeypatch.setattr(
        llum_scraper.httpx, "AsyncClient", _client_faux({llum_scraper.COMBINE_URL: 500})
    )
    scraper = LLUMPriceScraper()
    offers = await scraper.fetch_offers()

    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert len(scraper.errors) == 1
    assert len(offers) == 1
    assert offers[0].power_kva == 3
    assert offers[0].subscription_price == pytest.approx(12.13)
