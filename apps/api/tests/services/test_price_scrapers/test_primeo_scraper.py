"""Tests du scraper Priméo Énergie (grille « Offre Fixe Sereine »).

Le site ne publie plus ses prix en texte (tableau en image dans le PDF) : le
scraper ne doit jamais fabriquer d'offre à partir de valeurs codées en dur dans
un parseur — c'était ce qui régénérait l'offre retirée « Fixe -20% ».
"""

from datetime import UTC, datetime

import pytest
from src.services.price_scrapers import primeo_scraper
from src.services.price_scrapers.primeo_scraper import PrimeoEnergiePriceScraper

# Relevé exact de la grille GT-FD_Offre-Fixe-Sereine.pdf (prix TTC, 2026-12-15)
BASE_ATTENDU = {
    3: (16.31, 0.2475),
    6: (21.62, 0.2475),
    9: (27.35, 0.2464),
    12: (32.83, 0.2464),
    15: (38.00, 0.2464),
    18: (43.32, 0.2464),
    24: (54.68, 0.2464),
    30: (65.09, 0.2464),
    36: (75.61, 0.2464),
}
HC_HP_ATTENDU = {
    3: 21.16,
    6: 21.62,
    9: 27.35,
    12: 32.83,
    15: 38.00,
    18: 43.33,
    24: 54.68,
    30: 65.11,
    36: 75.61,
}
HP_ATTENDU = 0.2559
HC_ATTENDU = 0.2053
VALID_FROM_ATTENDU = datetime(2026, 11, 3, 23, 0, tzinfo=UTC)  # 04/11/2026 00:00 Paris


class _FakeResponse:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code = status_code
        self.content = content


def _client_faux(responses: dict[str, tuple[int, bytes]], appeles: list[str]):
    """Fabrique un faux ``httpx.AsyncClient`` : ``responses`` code l'issue par URL."""

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _FakeResponse:
            appeles.append(url)
            status, content = responses.get(url, (404, b""))
            return _FakeResponse(status, content)

    return _Client


def test_offres_fallback_offre_fixe_sereine():
    """Le relevé manuel produit exactement la grille vendue par le site."""
    scraper = PrimeoEnergiePriceScraper()
    offers = scraper._get_fallback_offers()

    assert len(offers) == 18  # BASE 9 puissances + HC/HP 9 puissances

    base = {o.power_kva: o for o in offers if o.offer_type == "BASE"}
    hc_hp = {o.power_kva: o for o in offers if o.offer_type == "HC_HP"}
    assert set(base) == set(BASE_ATTENDU)
    assert set(hc_hp) == set(HC_HP_ATTENDU)

    for power, (abonnement, kwh) in BASE_ATTENDU.items():
        offre = base[power]
        assert offre.name == "Offre Fixe Sereine"
        assert offre.subscription_price == pytest.approx(abonnement)
        assert offre.base_price == pytest.approx(kwh)
        assert offre.hp_price is None and offre.hc_price is None
        assert offre.valid_from == VALID_FROM_ATTENDU
        assert "31/07/2029" in offre.description
        assert "04/11/2026" in offre.description
        assert offre.description.endswith(f"{power} kVA")

    for power, abonnement in HC_HP_ATTENDU.items():
        offre = hc_hp[power]
        assert offre.name == "Offre Fixe Sereine"
        assert offre.subscription_price == pytest.approx(abonnement)
        assert offre.hp_price == pytest.approx(HP_ATTENDU)
        assert offre.hc_price == pytest.approx(HC_ATTENDU)
        assert offre.base_price is None
        assert offre.valid_from == VALID_FROM_ATTENDU


def test_aucune_offre_fantome():
    """Jamais d'offre retirée du site (« Fixe -20% ») dans les offres produites."""
    scraper = PrimeoEnergiePriceScraper()
    offers = scraper._get_fallback_offers()

    assert {o.name for o in offers} == {"Offre Fixe Sereine"}
    assert all("20%" not in (o.name or "") for o in offers)
    assert all("31/12/2026" not in (o.description or "") for o in offers)


@pytest.mark.asyncio
async def test_validate_data_accepte_le_releve():
    scraper = PrimeoEnergiePriceScraper()
    offers = scraper._get_fallback_offers()

    assert await scraper.validate_data(offers) is True


def test_candidate_urls_base_puis_defaut():
    """L'URL de la base passe en premier, celle du code sert de repli (sans doublon)."""
    url_base = "https://example.org/ancienne-grille.pdf"
    scraper = PrimeoEnergiePriceScraper(scraper_urls=[url_base])
    assert scraper._candidate_urls() == [url_base, PrimeoEnergiePriceScraper.TARIFF_PDF_URL]

    sans_doublon = PrimeoEnergiePriceScraper(
        scraper_urls=[PrimeoEnergiePriceScraper.TARIFF_PDF_URL]
    )
    assert sans_doublon._candidate_urls() == [PrimeoEnergiePriceScraper.TARIFF_PDF_URL]

    par_defaut = PrimeoEnergiePriceScraper()
    assert par_defaut._candidate_urls() == [PrimeoEnergiePriceScraper.TARIFF_PDF_URL]


@pytest.mark.asyncio
async def test_fetch_offers_grille_en_ligne(monkeypatch):
    """Grille accessible : offres du relevé, offer_url renseigné, relevé signalé."""
    url = PrimeoEnergiePriceScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        primeo_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, b"%PDF-1.4 grille")}, appeles),
    )

    scraper = PrimeoEnergiePriceScraper()
    offers = await scraper.fetch_offers()

    assert appeles == [url]
    assert len(offers) == 18
    assert all(o.offer_url == url for o in offers)
    # Le prix reste un relevé manuel : le signal de repli est toujours levé…
    assert scraper.used_fallback is True
    # …mais la raison dit que la grille est en ligne et que le tableau est une image.
    assert "image" in scraper.fallback_reason
    assert "HTTP" not in scraper.fallback_reason


@pytest.mark.asyncio
async def test_fetch_offers_url_morte_base_repli_sur_url_du_code(monkeypatch):
    """Une URL morte en base ne condamne pas le scraper : l'URL du code répond."""
    url_morte = "https://example.org/grille-retiree.pdf"
    url_code = PrimeoEnergiePriceScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        primeo_scraper.httpx,
        "AsyncClient",
        _client_faux({url_code: (200, b"%PDF-1.4 grille")}, appeles),
    )

    scraper = PrimeoEnergiePriceScraper(scraper_urls=[url_morte])
    offers = await scraper.fetch_offers()

    assert appeles == [url_morte, url_code]
    assert len(offers) == 18
    assert all(o.offer_url == url_code for o in offers)
    assert "HTTP 404" in scraper.fallback_reason


@pytest.mark.asyncio
async def test_fetch_offers_toutes_urls_inaccessibles(monkeypatch):
    """Tout est inaccessible : les offres du relevé sont quand même produites."""
    url = PrimeoEnergiePriceScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        primeo_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (404, b"")}, appeles),
    )

    scraper = PrimeoEnergiePriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 18
    assert all(o.offer_url is None for o in offers)
    assert scraper.used_fallback is True
    assert "HTTP 404" in scraper.fallback_reason


@pytest.mark.asyncio
async def test_fetch_offers_reponse_non_pdf(monkeypatch):
    """Une réponse 200 qui n'est pas un PDF (page d'erreur HTML) est rejetée."""
    url = PrimeoEnergiePriceScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        primeo_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, b"<html>introuvable</html>")}, appeles),
    )

    scraper = PrimeoEnergiePriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 18
    assert all(o.offer_url is None for o in offers)
    assert "non-PDF" in scraper.fallback_reason


@pytest.mark.asyncio
async def test_scrape_valide_les_offres(monkeypatch):
    """Le chemin complet (scrape + validation) retourne les 18 offres valides."""
    url = PrimeoEnergiePriceScraper.TARIFF_PDF_URL
    monkeypatch.setattr(
        primeo_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, b"%PDF-1.4 grille")}, []),
    )

    scraper = PrimeoEnergiePriceScraper()
    offers = await scraper.scrape()

    assert len(offers) == 18
    assert {o.name for o in offers} == {"Offre Fixe Sereine"}
