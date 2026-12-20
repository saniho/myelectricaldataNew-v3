"""Tests du scraper TotalEnergies (4 grilles PDF actuelles).

Les PDF ne sont pas embarqués dans le dépôt : les tests construisent les tableaux
tels que ``pdfplumber.extract_tables()`` les rend et vérifient le dispatch, les
prix, les dates et le repli sans accès réseau.
"""
from datetime import UTC, datetime

import pytest
from src.services.price_scrapers import totalenergies_scraper
from src.services.price_scrapers.base import OfferData
from src.services.price_scrapers.totalenergies_scraper import (
    TotalEnergiesPriceScraper,
)


class _FakePage:
    def __init__(self, text: str, tables: list[list[list[str | None]]]):
        self._text = text
        self._tables = tables

    def extract_text(self) -> str:
        return self._text

    def extract_tables(self):
        return self._tables


class _FakePdf:
    def __init__(self, page: _FakePage):
        self.pages = [page]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeResponse:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code = status_code
        self.content = content


def _client_faux(responses: dict[str, tuple[int, bytes]], appeles: list[str]):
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


def _table_fixe_base() -> list[list[str | None]]:
    rows = [["Puissance souscrite", "Abonnement", "Base", "Prix du kWh"]]
    for power, sub, kwh in [
        (3, "12,13", "0,2327"),
        (6, "15,86", "0,2327"),
        (9, "19,88", "0,2309"),
        (36, "53,88", "0,2309"),
    ]:
        rows.append([f"{power} kVA", "HT", sub, "HT", kwh])
    return rows


def _table_fixe_hchp() -> list[list[str | None]]:
    rows = [["Puissance souscrite", "Heures pleines", "Heures creuses"]]
    for power, sub, hp, hc in [
        (6, "16,05", "0,2497", "0,1833"),
        (36, "54,99", "0,2497", "0,1833"),
    ]:
        rows.append([f"{power} kVA", "HT", sub, "HT", hp, "HT", hc])
    return rows


def _table_heures_eco() -> list[list[str | None]]:
    header = ["Puissance souscrite"] + [""] * 17
    header[7] = "Heures pleines"
    header[9] = "Heures creuses"
    rows = [header]
    for power, sub, kwh, sub_h, hp, hc in [
        (3, "12,13", "0,2001", "12,13", "0,2142", "0,1589"),
        (6, "15,86", "0,2001", "15,86", "0,2142", "0,1589"),
        (9, "19,88", "0,1985", "20,16", "0,2142", "0,1589"),
    ]:
        row = [None] * 18
        row[0], row[2], row[6] = f"{power} kVA", sub, kwh
        row[7], row[9], row[13], row[17] = f"{power} kVA", sub_h, hp, hc
        rows.append(row)
    return rows


def _table_heures_eco_plus() -> list[list[str | None]]:
    rows = [["Puissance", "Heures pleines", "Heures creuses", "Vigilance"]]
    for power, sub, hp, hc, vig in [
        (6, "15,69", "0,1977", "0,1455", "0,6375"),
        (36, "52,72", "0,1977", "0,1455", "0,6375"),
    ]:
        rows.append(
            [f"{power} kVA", "HT", sub, "HT", hp, "HT", hc, "HT", vig]
        )
    return rows


def _table_charge_heures() -> list[list[str | None]]:
    rows = [["Puissance", "Heures pleines", "Heures creuses", "Heures Super Creuses"]]
    for power, sub, hp, hc, sc in [
        (6, "15,69", "0,2302", "0,1576", "0,1335"),
        (36, "52,72", "0,2302", "0,1576", "0,1335"),
    ]:
        row = [None] * 11
        row[0], row[2], row[4], row[6], row[9] = (
            f"{power} kVA", sub, hp, hc, sc
        )
        rows.append(row)
    return rows


def test_date_edition_francaise():
    date = totalenergies_scraper._parse_french_date("Édition du 1 déc. 2026")
    assert date == datetime(2026, 12, 1, tzinfo=UTC)
    date2 = totalenergies_scraper._parse_french_date("23 nov. 2026")
    assert date2 == datetime(2026, 11, 23, tzinfo=UTC)
    assert totalenergies_scraper._parse_french_date("sans date") is None


def test_parse_fixe_3_ans():
    scraper = TotalEnergiesPriceScraper()
    offers = scraper._parse_fixe_3ans(
        [_table_fixe_base(), _table_fixe_hchp()],
        datetime(2026, 11, 23, tzinfo=UTC),
    )
    assert len(offers) == 6  # 4 BASE (3/6/9/36 dans le tableau factice) + 2 HC/HP
    assert {o.name for o in offers} == {"Fixe 3 ans Electricité"}

    base6 = next(
        o for o in offers if o.offer_type == "BASE" and o.power_kva == 6
    )
    assert base6.subscription_price == pytest.approx(15.86)
    assert base6.base_price == pytest.approx(0.2327)
    assert base6.valid_from == datetime(2026, 11, 23, tzinfo=UTC)

    hchp6 = next(
        o for o in offers if o.offer_type == "HC_HP" and o.power_kva == 6
    )
    assert hchp6.subscription_price == pytest.approx(16.05)
    assert hchp6.hp_price == pytest.approx(0.2497)
    assert hchp6.hc_price == pytest.approx(0.1833)
    assert hchp6.base_price is None


def test_parse_heures_eco():
    scraper = TotalEnergiesPriceScraper()
    offers = scraper._parse_heures_eco(
        [_table_heures_eco()], datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert {o.name for o in offers} == {"Heures Eco Electricité"}
    base6 = next(o for o in offers if o.offer_type == "BASE" and o.power_kva == 6)
    assert base6.subscription_price == pytest.approx(15.86)
    assert base6.base_price == pytest.approx(0.2001)
    hchp9 = next(o for o in offers if o.offer_type == "HC_HP" and o.power_kva == 9)
    assert hchp9.subscription_price == pytest.approx(20.16)
    assert hchp9.hp_price == pytest.approx(0.2142)
    assert hchp9.hc_price == pytest.approx(0.1589)


def test_parse_heures_eco_plus_et_charge_heures():
    scraper = TotalEnergiesPriceScraper()
    eco_plus = scraper._parse_heures_eco_plus(
        [_table_heures_eco_plus()], datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert {o.name for o in eco_plus} == {"Heures Eco+"}
    assert all(o.offer_type == "HC_HP" for o in eco_plus)
    plus6 = next(o for o in eco_plus if o.power_kva == 6)
    assert plus6.subscription_price == pytest.approx(15.69)
    assert plus6.hp_price == pytest.approx(0.1977)
    assert plus6.hc_price == pytest.approx(0.1455)
    assert "Heures de Vigilance non modélisées" in plus6.description

    charge = scraper._parse_charge_heures(
        [_table_charge_heures()], datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert {o.name for o in charge} == {"Charge'Heures"}
    charge6 = next(o for o in charge if o.power_kva == 6)
    assert charge6.subscription_price == pytest.approx(15.69)
    assert charge6.hp_price == pytest.approx(0.2302)
    assert charge6.hc_price == pytest.approx(0.1576)
    assert "Heures Super Creuses non modélisées" in charge6.description


def test_parse_pdf_dispatch_et_dates(monkeypatch):
    scraper = TotalEnergiesPriceScraper()
    cases = [
        (
            "Offre Fixe 3 ans Electricité\n23 nov. 2026",
            [_table_fixe_base(), _table_fixe_hchp()],
            "Fixe 3 ans Electricité",
            datetime(2026, 11, 23, tzinfo=UTC),
        ),
        (
            "Offre Heures Eco Electricité\n1 déc. 2026",
            [_table_heures_eco()],
            "Heures Eco Electricité",
            datetime(2026, 12, 1, tzinfo=UTC),
        ),
        (
            "Offre Heures Eco+ Electricité\n1 déc. 2026",
            [_table_heures_eco_plus()],
            "Heures Eco+",
            datetime(2026, 12, 1, tzinfo=UTC),
        ),
        (
            "Offre Charge'Heures Electricité\n1 déc. 2026",
            [_table_charge_heures()],
            "Charge'Heures",
            datetime(2026, 12, 1, tzinfo=UTC),
        ),
    ]
    for text, tables, expected_name, expected_date in cases:
        monkeypatch.setattr(
            totalenergies_scraper.pdfplumber,
            "open",
            lambda *a, _t=text, _tab=tables, **k: _FakePdf(_FakePage(_t, _tab)),
        )
        offers = scraper._parse_pdf(b"%PDF")
        assert offers, text
        assert {o.name for o in offers} == {expected_name}
        assert all(o.valid_from == expected_date for o in offers)


def test_repli_quatre_grilles_et_aucune_ancienne_offre():
    scraper = TotalEnergiesPriceScraper()
    offers = scraper._get_fallback_offers()

    # 17 (Fixe) + 17 (Eco) + 8 (Eco+) + 8 (Charge) = 50 grilles
    assert len(offers) == 50
    assert {o.name for o in offers} == {
        "Fixe 3 ans Electricité",
        "Heures Eco Electricité",
        "Heures Eco+",
        "Charge'Heures",
    }
    # Les anciennes offres retirées ne doivent plus jamais être produites.
    assert all("Essentielle" not in o.name for o in offers)
    assert all("Verte Fixe" not in o.name for o in offers)
    assert all("Online" not in o.name for o in offers)


@pytest.mark.asyncio
async def test_validate_data_accepte_le_repli():
    scraper = TotalEnergiesPriceScraper()
    offers = scraper._get_fallback_offers()
    assert await scraper.validate_data(offers) is True


@pytest.mark.asyncio
async def test_fetch_offers_lit_les_quatre_pdfs(monkeypatch):
    urls = TotalEnergiesPriceScraper.DEFAULT_URLS
    appeles: list[str] = []
    monkeypatch.setattr(
        totalenergies_scraper.httpx,
        "AsyncClient",
        _client_faux({u: (200, b"%PDF") for u in urls}, appeles),
    )

    async def _inline(func, *args):
        return func(*args)

    monkeypatch.setattr(totalenergies_scraper, "run_sync_in_thread", _inline)
    scraper = TotalEnergiesPriceScraper()
    monkeypatch.setattr(
        scraper,
        "_parse_pdf",
        lambda content: [
            OfferData(
                name="Fixe 3 ans Electricité",
                offer_type="BASE",
                description="test",
                subscription_price=15.86,
                base_price=0.2327,
                power_kva=6,
                valid_from=datetime(2026, 11, 23, tzinfo=UTC),
            )
        ],
    )
    offers = await scraper.fetch_offers()

    assert appeles == urls
    assert len(offers) == 4
    assert scraper.site_read is True
    assert scraper.used_fallback is False
    assert {o.offer_url for o in offers} == set(urls)


@pytest.mark.asyncio
async def test_fetch_offers_lecture_partielle_non_site_read(monkeypatch):
    urls = TotalEnergiesPriceScraper.DEFAULT_URLS
    appeles: list[str] = []
    responses = {u: (200, b"%PDF") for u in urls}
    responses[urls[-1]] = (404, b"")
    monkeypatch.setattr(
        totalenergies_scraper.httpx,
        "AsyncClient",
        _client_faux(responses, appeles),
    )

    async def _inline(func, *args):
        return func(*args)

    monkeypatch.setattr(totalenergies_scraper, "run_sync_in_thread", _inline)
    scraper = TotalEnergiesPriceScraper()
    monkeypatch.setattr(
        scraper,
        "_parse_pdf",
        lambda content: [
            OfferData(
                name="Fixe 3 ans Electricité",
                offer_type="BASE",
                description="test",
                subscription_price=15.86,
                base_price=0.2327,
                power_kva=6,
                valid_from=datetime(2026, 11, 23, tzinfo=UTC),
            )
        ],
    )
    offers = await scraper.fetch_offers()

    assert len(offers) == 3
    assert scraper.site_read is False
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_fetch_offers_echec_total_repli(monkeypatch):
    urls = TotalEnergiesPriceScraper.DEFAULT_URLS
    appeles: list[str] = []
    monkeypatch.setattr(
        totalenergies_scraper.httpx,
        "AsyncClient",
        _client_faux({}, appeles),
    )

    scraper = TotalEnergiesPriceScraper()
    offers = await scraper.fetch_offers()

    assert appeles == urls
    assert len(offers) == 50
    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert "HTTP 404" in scraper.fallback_reason
