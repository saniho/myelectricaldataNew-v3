"""Tests du scraper ALPIQ (offre unique « Électricité Sérénité »)."""
from datetime import UTC, datetime

import pytest
from src.services.price_scrapers import alpiq_scraper
from src.services.price_scrapers.alpiq_scraper import AlpiqScraper


class _FakePage:
    def __init__(self, text: str, tables):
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


def _table_alpiq() -> list[list[str | None]]:
    """Table 1 simplifiée avec la structure réelle (18 colonnes, cellules fusionnées)."""
    header = ["Puissance souscrite", "Abonnement", "Prix du kWh", "ALPIQ"]
    header = header + [None] * (18 - len(header))
    rows = [header[:] for _ in range(6)]
    rows[0][0] = "Puissance souscrite"
    rows[0][2] = "Abonnement mensuel"
    rows[0][3] = "Prix du kWh"
    rows[0][6] = "Alpiq"
    rows[1][3] = "Tarifs réglementés"
    rows[1][5] = "Tarif Alpiq"

    def row_base(power, sub, kwh=None, kwh_ht=None, kwh_ttc_col4=None):
        row = [None] * 18
        row[0] = f"{power} kVA"
        row[1] = "HT"
        row[2] = sub
        if kwh_ht is not None:
            row[3] = kwh_ht
        if kwh_ttc_col4 is not None:
            row[4] = kwh_ttc_col4
        if kwh is not None:
            row[6] = kwh
        return row

    def row_hchp(power, sub, hp, hc):
        row = [None] * 18
        row[7] = f"{power} kVA"
        row[8] = "HT"
        row[9] = sub
        row[12] = "0,147161"
        row[13] = hp
        row[16] = "0,101291"
        row[17] = hc
        return row

    rows.append(row_base(3, "12,13", kwh="0,199248"))
    r6 = row_hchp(6, "15,86", "0,213337", "0,158293")
    r6[0], r6[2] = "6 kVA", "15,86"
    rows.append(r6)
    rows.append(row_base(7, "17,20", kwh="0,197695"))
    rows.append(row_base(9, "19,88"))
    rows.append(row_hchp(36, "53,88", "0,213337", "0,158293"))
    return rows


def test_extract_validity_date_formats():
    scraper = AlpiqScraper()
    assert scraper._extract_validity_date(
        "Valable à compter du 01/11/2026"
    ) == datetime(2026, 11, 1, tzinfo=UTC)
    assert scraper._extract_validity_date(
        "Valable à compter du 1er novembre 2026"
    ) == datetime(2026, 11, 1, tzinfo=UTC)
    assert scraper._extract_validity_date("pas de date") is None


def test_parse_tables_prix_et_abonnements():
    scraper = AlpiqScraper()
    offers = scraper._parse_tables(
        [_table_alpiq()], datetime(2026, 11, 1, tzinfo=UTC)
    )
    assert {o.name for o in offers} == {"Électricité Sérénité"}
    assert {o.offer_type for o in offers} == {"BASE", "HC_HP"}

    base = {o.power_kva: o for o in offers if o.offer_type == "BASE"}
    # 3 kVA et 6 kVA palier 0,199248 ; 9 kVA palier 7-36 kVA 0,197695 (porté par current_base)
    assert base[3].base_price == pytest.approx(0.199248)
    assert base[6].base_price == pytest.approx(0.199248)
    assert base[9].base_price == pytest.approx(0.197695)
    assert base[3].subscription_price == pytest.approx(12.13)
    assert base[6].subscription_price == pytest.approx(15.86)
    assert base[9].subscription_price == pytest.approx(19.88)
    assert all(o.valid_from == datetime(2026, 11, 1, tzinfo=UTC) for o in offers)

    hchp = {o.power_kva: o for o in offers if o.offer_type == "HC_HP"}
    assert set(hchp) == {6, 36}
    assert hchp[6].subscription_price == pytest.approx(15.86)
    assert hchp[6].hp_price == pytest.approx(0.213337)
    assert hchp[6].hc_price == pytest.approx(0.158293)
    assert hchp[36].subscription_price == pytest.approx(53.88)
    assert hchp[36].hp_price == pytest.approx(0.213337)
    assert hchp[36].hc_price == pytest.approx(0.158293)


def test_parse_pdf_dispatch(monkeypatch):
    scraper = AlpiqScraper()
    monkeypatch.setattr(
        alpiq_scraper.pdfplumber,
        "open",
        lambda *a, **k: _FakePdf(
            _FakePage(
                "Offre Électricité Sérénité\nValable à compter du 01/11/2026",
                [_table_alpiq()],
            )
        ),
    )
    offers = scraper._parse_pdf(b"%PDF")
    assert offers
    assert {o.name for o in offers} == {"Électricité Sérénité"}
    assert all(o.valid_from == datetime(2026, 11, 1, tzinfo=UTC) for o in offers)


def test_parse_pdf_autre_offre_ignoree(monkeypatch):
    scraper = AlpiqScraper()
    monkeypatch.setattr(
        alpiq_scraper.pdfplumber,
        "open",
        lambda *a, **k: _FakePdf(
            _FakePage("Offre Électricité Référence -4%", [_table_alpiq()])
        ),
    )
    assert scraper._parse_pdf(b"%PDF") == []


def test_repli_offre_serenite_uniquement():
    scraper = AlpiqScraper()
    offers = scraper._get_fallback_offers()

    # 9 BASE (3..36) + 8 HC/HP (6..36)
    assert len(offers) == 17
    assert {o.name for o in offers} == {"Électricité Sérénité"}
    assert all("Stable" not in o.name for o in offers)
    assert all("Référence" not in o.name for o in offers)
    assert all("Eco" not in o.name for o in offers)

    base3 = next(o for o in offers if o.offer_type == "BASE" and o.power_kva == 3)
    assert base3.subscription_price == pytest.approx(12.13)
    assert base3.base_price == pytest.approx(0.199248)
    base36 = next(o for o in offers if o.offer_type == "BASE" and o.power_kva == 36)
    assert base36.base_price == pytest.approx(0.197695)

    hchp6 = next(o for o in offers if o.offer_type == "HC_HP" and o.power_kva == 6)
    assert hchp6.subscription_price == pytest.approx(15.86)
    assert hchp6.hp_price == pytest.approx(0.213337)
    assert hchp6.hc_price == pytest.approx(0.158293)
    assert all(o.valid_from == AlpiqScraper.VALID_FROM for o in offers)


@pytest.mark.asyncio
async def test_validate_data_accepte_le_repli():
    scraper = AlpiqScraper()
    assert await scraper.validate_data(scraper._get_fallback_offers()) is True


@pytest.mark.asyncio
async def test_fetch_offers_pdf_en_ligne(monkeypatch):
    url = AlpiqScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        alpiq_scraper.httpx,
        "AsyncClient",
        _client_faux({url: (200, b"%PDF")}, appeles),
    )

    async def _inline(func, *args):
        return func(*args)

    monkeypatch.setattr(alpiq_scraper, "run_sync_in_thread", _inline)
    scraper = AlpiqScraper()
    monkeypatch.setattr(
        scraper,
        "_parse_pdf",
        lambda content: scraper._get_fallback_offers(),
    )
    offers = await scraper.fetch_offers()
    assert appeles == [url]
    assert len(offers) == 17
    assert all(o.offer_url == url for o in offers)
    assert scraper.site_read is True
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_fetch_offers_url_morte_utilise_url_du_code(monkeypatch):
    url_morte = "https://example.org/PRIX_STABLE_18.pdf"
    url_code = AlpiqScraper.TARIFF_PDF_URL
    appeles: list[str] = []
    monkeypatch.setattr(
        alpiq_scraper.httpx,
        "AsyncClient",
        _client_faux({url_code: (200, b"%PDF")}, appeles),
    )

    async def _inline(func, *args):
        return func(*args)

    monkeypatch.setattr(alpiq_scraper, "run_sync_in_thread", _inline)
    scraper = AlpiqScraper(scraper_urls=[url_morte])
    monkeypatch.setattr(
        scraper,
        "_parse_pdf",
        lambda content: scraper._get_fallback_offers(),
    )
    offers = await scraper.fetch_offers()
    assert appeles == [url_morte, url_code]
    assert len(offers) == 17
    # Une URL en erreur suivie d'une lecture réussie : site_read reste faux (lecture non propre)
    assert scraper.site_read is False
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_fetch_offers_echec_total_repli(monkeypatch):
    appeles: list[str] = []
    monkeypatch.setattr(
        alpiq_scraper.httpx,
        "AsyncClient",
        _client_faux({}, appeles),
    )
    scraper = AlpiqScraper()
    offers = await scraper.fetch_offers()
    assert len(offers) == 17
    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert "HTTP 404" in scraper.fallback_reason
