"""Urban Solar : les trois grilles particulières sont lues sans repli (issue #1, phase 4, lot 4).

Échantillon : les PDF publics de `urbansolarenergy.fr/tarifs/` (tous datés « Au 01/08/2026 ») :
SMB Particuliers (deux options : BASE et HP/HC), BV Particulier BASE et BV Particulier HP/HC.
Le test vérifie la lecture positionnelle des abonnements mensuels **TTC** et des prix du kWh
TTC, l'identification **par le contenu** du PDF (jamais par l'URL), la césure de la cellule
d'énergie BV Base ({3, 6} kVA vs {9 → 36} kVA), le rejet du PDF professionnel (HT seul) et
le refus de conclure (`site_read`) quand une source manque (MED-165).
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.services.price_scrapers import urbansolar_scraper
from src.services.price_scrapers.urbansolar_scraper import UrbanSolarPriceScraper

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "urbansolar"
SMB = FIXTURES / "TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf"
BV_BASE = FIXTURES / "TARIFS-BV-PARTICULIER-BASE.pdf"
BV_HPHC = FIXTURES / "TARIFS-BV-PARTICULIER-HPHC.pdf"

NOM_SMB_BASE = "Urban Solar SMB Base"
NOM_SMB_HPHC = "Urban Solar SMB HP/HC"
NOM_BV_BASE = "Urban Solar BV Base"
NOM_BV_HPHC = "Urban Solar BV HP/HC"

ABOS_SMB_BASE = [12.17, 15.95, 20.02, 23.94, 27.62, 31.41, 39.49, 46.92, 54.41]
ABOS_SMB_HPHC = [16.18, 20.35, 24.96, 29.75, 34.55, 44.14, 53.73, 63.32]
ABOS_BV_BASE = [13.31, 17.08, 21.15, 25.07, 28.75, 32.54, 40.62, 48.05, 55.54]
ABOS_BV_HPHC = [17.31, 21.48, 26.09, 30.88, 35.68, 45.27, 54.86, 64.45]

PUISSANCES_9 = [3, 6, 9, 12, 15, 18, 24, 30, 36]
PUISSANCES_8 = [6, 9, 12, 15, 18, 24, 30, 36]

# Fichiers réels servis par le client factice, indexés par fragment d'URL.
_GRILLES = {
    "TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf": SMB,
    "TARIFS-BV-PARTICULIER-BASE.pdf": BV_BASE,
    "TARIFS-BV-PARTICULIER-HPHC.pdf": BV_HPHC,
    "TARIFS-SMB-PROFESSIONNELS-HP-HC-AOUT.pdf": FIXTURES / "TARIFS-SMB-PROFESSIONNELS.pdf",
}


class _Reponse:
    def __init__(self, status: int, content: bytes = b""):
        self.status_code = status
        self.content = content


def _client_faux(statuses: dict[str, int] | None = None):
    """Client httpx factice qui sert les grilles, défaut HTTP 200."""
    statuses = statuses or {}

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _Reponse:
            for fragment, path in _GRILLES.items():
                if fragment in url:
                    code = statuses.get(fragment, statuses.get(url, 200))
                    if code != 200:
                        return _Reponse(code)
                    return _Reponse(200, path.read_bytes())
            return _Reponse(404)

    return _Client


def _parse(path: Path, url: str = "https://exemple.fr/grille.pdf") -> list:
    return UrbanSolarPriceScraper()._parse_pdf(path.read_bytes(), url)


def _par_nom(offers: list, name: str) -> list:
    return sorted(
        (o for o in offers if o.name == name), key=lambda o: o.power_kva
    )


def test_grille_smb_lue_entierement():
    """SMB : deux options d'un même PDF — BASE 9 puissances, HP/HC 8 (3 kVA absent)."""
    offres = _parse(SMB)
    base = _par_nom(offres, NOM_SMB_BASE)
    hphc = _par_nom(offres, NOM_SMB_HPHC)

    assert [o.power_kva for o in base] == PUISSANCES_9
    assert [o.subscription_price for o in base] == ABOS_SMB_BASE
    assert all(o.offer_type == "BASE" for o in base)
    assert {o.base_price for o in base} == {0.2180}
    assert all(o.hp_price is None and o.hc_price is None for o in base)

    assert [o.power_kva for o in hphc] == PUISSANCES_8
    assert [o.subscription_price for o in hphc] == ABOS_SMB_HPHC
    assert all(o.offer_type == "HC_HP" for o in hphc)
    assert {o.hp_price for o in hphc} == {0.2377}
    assert {o.hc_price for o in hphc} == {0.1750}
    assert all(o.base_price is None for o in hphc)
    assert {o.valid_from for o in offres} == {datetime(2026, 8, 1, tzinfo=UTC)}
    assert len(offres) == 17


def test_grille_bv_base_lue_entierement():
    """BV Base : 9 puissances, césure de la cellule d'énergie {3, 6} vs {9 → 36}."""
    offres = _par_nom(_parse(BV_BASE), NOM_BV_BASE)

    assert [o.power_kva for o in offres] == PUISSANCES_9
    assert [o.subscription_price for o in offres] == ABOS_BV_BASE
    assert all(o.offer_type == "BASE" for o in offres)
    # La ligne y=342.7 sépare deux cellules : 0,2001 (3-6 kVA), 0,1985 (9-36 kVA).
    assert {o.power_kva: o.base_price for o in offres} == {
        3: 0.2001, 6: 0.2001, 9: 0.1985, 12: 0.1985, 15: 0.1985,
        18: 0.1985, 24: 0.1985, 30: 0.1985, 36: 0.1985,
    }
    assert len(offres) == 9


def test_grille_bv_hphc_lue_entierement():
    """BV HP/HC : 8 puissances (3 kVA sans abonnement), prix HP et HC uniques."""
    offres = _par_nom(_parse(BV_HPHC), NOM_BV_HPHC)

    assert [o.power_kva for o in offres] == PUISSANCES_8
    assert [o.subscription_price for o in offres] == ABOS_BV_HPHC
    assert all(o.offer_type == "HC_HP" for o in offres)
    assert {o.hp_price for o in offres} == {0.2142}
    assert {o.hc_price for o in offres} == {0.1589}
    assert len(offres) == 8


def test_toutes_grilles_produisent_34_offres():
    """Les trois PDF combinés : 34 offres uniques (9+8+9+8)."""
    offres = []
    for path in (SMB, BV_BASE, BV_HPHC):
        offres.extend(_parse(path))

    cles = {(o.name, o.offer_type, o.power_kva) for o in offres}
    assert len(offres) == 34
    assert len(cles) == 34
    assert {o.name for o in offres} == {
        NOM_SMB_BASE, NOM_SMB_HPHC, NOM_BV_BASE, NOM_BV_HPHC
    }


def test_identification_par_contenu_pas_par_url():
    """L'offre se déduit du contenu du PDF, pas de l'URL passée en paramètre."""
    for path, nom in (
        (SMB, NOM_SMB_BASE),
        (BV_BASE, NOM_BV_BASE),
        (BV_HPHC, NOM_BV_HPHC),
    ):
        offres = _parse(path, url="https://exemple.fr/autre/nom.pdf")
        assert nom in {o.name for o in offres}
        assert all(o.offer_url == "https://exemple.fr/autre/nom.pdf" for o in offres)


def test_prix_publies_en_ttc():
    """Convention TTC : l'abonnement et le kWh retenus sont ceux de la colonne TTC."""
    smb = _parse(SMB)
    # 3 kVA : 9,22 € HT / 12,17 € TTC ; kWh 0,1510 HTT / 0,2180 TTC.
    base3 = _par_nom(smb, NOM_SMB_BASE)[0]
    assert base3.subscription_price == 12.17
    assert base3.base_price == 0.2180
    # HP/HC : 16,18 € TTC (jamais 11,94 € HT).
    hphc6 = _par_nom(smb, NOM_SMB_HPHC)[0]
    assert hphc6.power_kva == 6
    assert hphc6.subscription_price == 16.18


def test_document_etranger_rejete():
    """Le PDF professionnel (HT seul, hors périmètre) lève ValueError : source en erreur."""
    pro = FIXTURES / "TARIFS-SMB-PROFESSIONNELS.pdf"
    with pytest.raises(ValueError):
        UrbanSolarPriceScraper()._parse_pdf(pro.read_bytes(), "https://exemple.fr/pro.pdf")


@pytest.mark.asyncio
async def test_fetch_offers_lit_les_trois_grilles(monkeypatch):
    """Les trois grilles sont lues : 34 offres, aucune erreur, `site_read` vrai."""
    monkeypatch.setattr(urbansolar_scraper.httpx, "AsyncClient", _client_faux())
    scraper = UrbanSolarPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 34
    assert scraper.site_read is True
    assert scraper.errors == []
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_source_absente_empeche_site_read(monkeypatch):
    """Une grille inaccessible : `site_read` reste faux, repli sur la grille connue."""
    monkeypatch.setattr(
        urbansolar_scraper.httpx,
        "AsyncClient",
        _client_faux({"TARIFS-BV-PARTICULIER-HPHC.pdf": 404}),
    )
    scraper = UrbanSolarPriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 26  # 17 SMB + 9 BV Base lues, mais site_read faux
    assert scraper.site_read is False
    assert scraper.used_fallback is False
    assert len(scraper.errors) == 1
    assert "HTTP 404" in scraper.errors[0]


@pytest.mark.asyncio
async def test_repli_sans_conclusion(monkeypatch):
    """Aucune source lue : repli sur la grille connue, `site_read` reste faux."""
    monkeypatch.setattr(
        urbansolar_scraper.httpx,
        "AsyncClient",
        _client_faux({
            "TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf": 500,
            "TARIFS-BV-PARTICULIER-BASE.pdf": 500,
            "TARIFS-BV-PARTICULIER-HPHC.pdf": 500,
        }),
    )
    scraper = UrbanSolarPriceScraper()
    offers = await scraper.fetch_offers()

    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert len(scraper.errors) == 3
    assert len(offers) == 1
    assert offers[0].power_kva == 3
    assert offers[0].subscription_price == pytest.approx(12.17)
    assert offers[0].base_price == pytest.approx(0.2180)


@pytest.mark.asyncio
async def test_url_pro_encore_configee_bloquee(monkeypatch):
    """URL pro laissée en base : lecture ratée → erreur, `site_read` faux, repli."""
    monkeypatch.setattr(urbansolar_scraper.httpx, "AsyncClient", _client_faux())
    scraper = UrbanSolarPriceScraper(
        scraper_urls=["https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
                      "TARIFS-SMB-PROFESSIONNELS-HP-HC-AOUT.pdf"]
    )
    offers = await scraper.fetch_offers()

    assert scraper.site_read is False
    assert scraper.used_fallback is True
    assert len(scraper.errors) == 1
    assert "TARIFS PARTICULIERS" in scraper.errors[0]
    assert len(offers) == 1
