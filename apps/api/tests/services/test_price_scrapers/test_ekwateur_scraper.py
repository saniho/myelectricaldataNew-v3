"""Tests du scraper Ekwateur (offres 100% européenne / 100% française)."""
from datetime import UTC, datetime

import pytest
from src.services.price_scrapers import ekwateur_scraper
from src.services.price_scrapers.ekwateur_scraper import EkwateurScraper

SUBSCRIPTIONS = {
    3: 12.13,
    6: 15.86,
    9: 19.88,
    12: 23.76,
    15: 27.40,
    18: 31.14,
    24: 39.14,
    30: 46.47,
    36: 53.88,
}

HTML_OFFRES = """
<html><body>
<article><h3>Offre 100% européenne</h3><p>Prix fixe pendant 1 an</p></article>
<article><h3>Offre 100% française</h3><p>Prix fixe pendant 1 an</p></article>
</body></html>
"""


class _FakeResponse:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text


def _client_faux(responses: dict[str, tuple[int, str]], appeles: list[str]):
    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _FakeResponse:
            appeles.append(url)
            status, text = responses.get(url, (404, ""))
            return _FakeResponse(status, text)

    return _Client


def test_extract_live_offer_names():
    scraper = EkwateurScraper()
    assert scraper._extract_live_offer_names(HTML_OFFRES) == [
        "Offre 100% européenne",
        "Offre 100% française",
    ]
    assert scraper._extract_live_offer_names(
        "<html><body><h3>Offre 100% française</h3></body></html>"
    ) == ["Offre 100% française"]
    assert scraper._extract_live_offer_names("<html><body>rien</body></html>") == []


def test_grille_documentee_deux_offres_completes():
    scraper = EkwateurScraper()
    offers = scraper._build_offers(EkwateurScraper.OFFER_NAMES)

    # 2 offres x (9 BASE + 9 HC/HP) = 36 grilles
    assert len(offers) == 36
    assert {o.name for o in offers} == {
        "Offre 100% européenne",
        "Offre 100% française",
    }
    assert {o.offer_type for o in offers} == {"BASE", "HC_HP"}

    by_key = {(o.name, o.offer_type, o.power_kva): o for o in offers}
    for power, sub in SUBSCRIPTIONS.items():
        for name in EkwateurScraper.OFFER_NAMES:
            for offer_type in ("BASE", "HC_HP"):
                offer = by_key[(name, offer_type, power)]
                assert offer.subscription_price == pytest.approx(sub)
                assert offer.valid_from == datetime(2026, 9, 30, 22, 0, tzinfo=UTC)

    # Europe : palier 3-6 kVA / 9-36 kVA, HP 0,21878 / HC 0,17174
    for power, kwh in [(3, 0.17534), (6, 0.17534), (9, 0.19082), (36, 0.19082)]:
        assert by_key[("Offre 100% européenne", "BASE", power)].base_price == pytest.approx(kwh)
    for power in SUBSCRIPTIONS:
        hp_hc = by_key[("Offre 100% européenne", "HC_HP", power)]
        assert hp_hc.hp_price == pytest.approx(0.21878)
        assert hp_hc.hc_price == pytest.approx(0.17174)

    # France : 3-6 kVA 0,1838 / 9-36 kVA 0,1906, HP 0,2173 / HC 0,1732
    for power, kwh in [(3, 0.1838), (6, 0.1838), (9, 0.1906), (36, 0.1906)]:
        assert by_key[("Offre 100% française", "BASE", power)].base_price == pytest.approx(kwh)
    for power in SUBSCRIPTIONS:
        hp_hc = by_key[("Offre 100% française", "HC_HP", power)]
        assert hp_hc.hp_price == pytest.approx(0.2173)
        assert hp_hc.hc_price == pytest.approx(0.1732)

    # Plus aucune ancienne offre produite.
    assert all("Electricité" not in o.name for o in offers)
    assert all("Voiture" not in o.name for o in offers)
    assert all("Prix fixe" not in o.name for o in offers)


@pytest.mark.asyncio
async def test_validate_data():
    scraper = EkwateurScraper()
    offers = scraper._build_offers(EkwateurScraper.OFFER_NAMES)
    assert await scraper.validate_data(offers) is True
    assert await scraper.validate_data([]) is False


def test_candidate_urls_base_puis_defaut():
    url_base = "https://ekwateur.fr/prix-kwh-electricite-abonnement-ekwateur/"
    scraper = EkwateurScraper(scraper_urls=[url_base])
    assert scraper._candidate_urls() == [url_base, EkwateurScraper.OFFERS_PAGE_URL]
    par_defaut = EkwateurScraper()
    assert par_defaut._candidate_urls() == [EkwateurScraper.OFFERS_PAGE_URL]


@pytest.mark.asyncio
async def test_fetch_offers_page_live_verifie_les_noms(monkeypatch):
    url = EkwateurScraper.OFFERS_PAGE_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        ekwateur_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, HTML_OFFRES)}, appeles),
    )
    scraper = EkwateurScraper()
    offers = await scraper.fetch_offers()

    assert appeles == [url]
    assert len(offers) == 36
    assert all(o.offer_url == url for o in offers)
    # La page a été lue (noms constatés) : site_read vrai ; prix issus de la grille documentée.
    assert scraper.site_read is True
    assert scraper.used_fallback is True
    assert "01/10/2026" in scraper.fallback_reason


@pytest.mark.asyncio
async def test_fetch_offers_page_lue_sans_offres_ne_ressuscite_rien(monkeypatch):
    url = EkwateurScraper.OFFERS_PAGE_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        ekwateur_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, "<html><body>plus d'offres</body></html>")}, appeles),
    )
    scraper = EkwateurScraper()
    offers = await scraper.fetch_offers()

    assert appeles == [url]
    assert offers == []
    assert scraper.site_read is False


@pytest.mark.asyncio
async def test_fetch_offers_ancienne_url_en_base_repli_sur_page_du_code(monkeypatch):
    url_morte = "https://ekwateur.fr/prix-kwh-electricite-abonnement-ekwateur/"
    url_code = EkwateurScraper.OFFERS_PAGE_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        ekwateur_scraper.httpx,
        "AsyncClient",
        _client_faux({url_morte: (404, ""), url_code: (200, HTML_OFFRES)}, appeles),
    )
    scraper = EkwateurScraper(scraper_urls=[url_morte])
    offers = await scraper.fetch_offers()

    assert appeles == [url_morte, url_code]
    assert len(offers) == 36
    assert all(o.offer_url == url_code for o in offers)
    assert scraper.site_read is True


@pytest.mark.asyncio
async def test_fetch_offers_site_inaccessible_garde_grille_documentee(monkeypatch):
    appeles: list[str] = []
    monkeypatch.setattr(
        ekwateur_scraper.httpx,
        "AsyncClient",
        _client_faux({}, appeles),
    )
    scraper = EkwateurScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 36
    assert scraper.site_read is False
    assert scraper.used_fallback is True
    assert "HTTP 404" in scraper.fallback_reason
