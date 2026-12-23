"""Scraper Gaz de Bordeaux : lecture de l'API de souscription (issue #1, phase 4).

Les échantillons sont les réponses réelles de
`https://souscription.gazdebordeaux.fr/api/prices/elec/<tar_code>/33000` :
9 puissances (3 à 36 kVA). Les puissances ≥ 18 kVA sont publiées sans
`abonnementBase`/`consommationBase` (option BASE non proposée) mais avec
`abonnementHPHC` + prix HP/HC : elles doivent produire une offre HC/HP, pas être
ignorées (régression qui fermait à tort les grilles 18-36 kVA).
"""
import json
from pathlib import Path

import pytest
from src.services.price_scrapers import gdb_scraper
from src.services.price_scrapers.gdb_scraper import GazDeBordeauxPriceScraper

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gdb"

URLS = {
    "EVFIX_3D6": "novafixe.json",
    "EVFLX_2D6": "novaflex.json",
}


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


def _client_faux(statuses: dict[str, int] | None = None, appeles: list[str] | None = None):
    """Client httpx factice : sert les fixtures par tar_code, défaut HTTP 200."""
    statuses = statuses or {}

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url: str) -> _FakeResponse:
            if appeles is not None:
                appeles.append(url)
            for tar_code, fichier in URLS.items():
                if f"/api/prices/elec/{tar_code}/" in url:
                    code = statuses.get(tar_code, 200)
                    if code != 200:
                        return _FakeResponse(code)
                    payload = json.loads((FIXTURES / fichier).read_text())
                    return _FakeResponse(200, payload)
            return _FakeResponse(404)

    return _Client


def _par_offre(offers, name: str, offer_type: str) -> list:
    return sorted(
        (o for o in offers if o.name == name and o.offer_type == offer_type),
        key=lambda o: o.power_kva,
    )


@pytest.mark.asyncio
async def test_les_puissances_sans_abonnement_base_restent_en_hc_hp(monkeypatch):
    """18-36 kVA sans `abonnementBase` : saut seulement du bloc BASE, HC/HP lu."""
    monkeypatch.setattr(gdb_scraper.httpx, "AsyncClient", _client_faux())
    offers = await GazDeBordeauxPriceScraper().fetch_offers()

    fixe = _par_offre(offers, "NovaFixe Elec", "BASE")
    assert [o.power_kva for o in fixe] == [3, 6, 9, 12, 15]

    hc_hp = _par_offre(offers, "NovaFixe Elec", "HC_HP")
    assert [o.power_kva for o in hc_hp] == [6, 9, 12, 15, 18, 24, 30, 36]
    # Puissance ≥ 18 kVA : abonnement HP/HC publié, prix HP/HC présents, pas de BASE
    haute = hc_hp[-1]
    assert haute.power_kva == 36
    assert haute.subscription_price == pytest.approx(53.88)
    assert haute.hp_price == pytest.approx(0.208896)
    assert haute.hc_price == pytest.approx(0.155244)
    assert haute.base_price is None


@pytest.mark.asyncio
async def test_les_deux_offres_sont_lues_entierement(monkeypatch):
    monkeypatch.setattr(gdb_scraper.httpx, "AsyncClient", _client_faux())
    scraper = GazDeBordeauxPriceScraper()
    offers = await scraper.fetch_offers()

    # 2 offres x (5 BASE + 8 HC/HP) = 26 grilles, toutes les puissances couvertes
    assert len(offers) == 26
    assert scraper.site_read is True
    flex = _par_offre(offers, "NovaFlex Elec", "HC_HP")
    assert [o.power_kva for o in flex] == [6, 9, 12, 15, 18, 24, 30, 36]
    assert flex[0].hp_price == pytest.approx(0.212448)
    assert flex[0].hc_price == pytest.approx(0.15768)


@pytest.mark.asyncio
async def test_une_source_en_erreur_empeche_site_read(monkeypatch):
    """Une source inaccessible : on lit ce qui est accessible sans conclure sur le reste."""
    appeles: list[str] = []
    monkeypatch.setattr(
        gdb_scraper.httpx, "AsyncClient", _client_faux({"EVFIX_3D6": 500}, appeles)
    )
    scraper = GazDeBordeauxPriceScraper()
    offers = await scraper.fetch_offers()

    assert scraper.site_read is False
    assert offers  # NovaFlex reste lue
    assert all(o.name == "NovaFlex Elec" for o in offers)
    assert len(offers) == 13


@pytest.mark.asyncio
async def test_toutes_sources_en_erreur_aucune_offre(monkeypatch):
    monkeypatch.setattr(
        gdb_scraper.httpx, "AsyncClient", _client_faux({"EVFIX_3D6": 500, "EVFLX_2D6": 500})
    )
    scraper = GazDeBordeauxPriceScraper()
    offers = await scraper.fetch_offers()

    assert offers == []
    assert scraper.site_read is False
