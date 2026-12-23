"""Plenitude : les deux grilles PDF officielles sont lues sans repli (issue #1, phase 4).

Les échantillons sont les documents publics d'eniplenitude.fr : la grille « Pleniweb 1 an »
(10 nombres par ligne, option Base + HP/HC) et la grille « Plenifix 1 an » (le 3 kVA n'a
pas de colonne HP/HC). Le test vérifie la lecture des lignes de tableau, la conversion de
l'abonnement annuel en €/mois TTC et le refus de conclure (`site_read`) quand une source
manque (MED-165).
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.services.price_scrapers import plenitude_scraper
from src.services.price_scrapers.plenitude_scraper import PlenitudePriceScraper

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "plenitude"

WEB = FIXTURES / "pleniweb.pdf"
FIXE = FIXTURES / "plenifix.pdf"

# Abonnements mensuels TTC (abonnement annuel TTC / 12), identiques pour les deux offres.
ABOS = [14.53, 18.26, 22.28, 26.16, 29.8, 33.54, 41.54, 48.87, 56.81]
POWERS = [3, 6, 9, 12, 15, 18, 24, 30, 36]


class _Reponse:
    def __init__(self, status: int, content: bytes = b""):
        self.status_code = status
        self.content = content


def _client_faux(statuses: dict[str, int] | None = None):
    """Client httpx factice qui sert les deux grilles, défaut HTTP 200."""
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
            if "pleniweb" in url:
                return _Reponse(200, WEB.read_bytes())
            if "plenifix" in url:
                return _Reponse(200, FIXE.read_bytes())
            return _Reponse(404)

    return _Client


def _parse(fichier: Path, url: str | None = None) -> list:
    return PlenitudePriceScraper()._parse_pdf(
        fichier.read_bytes(), url or fichier.name
    )


def _par_type(offers: list, offer_type: str) -> list:
    return sorted(
        (o for o in offers if o.offer_type == offer_type), key=lambda o: o.power_kva
    )


def test_grille_pleniweb_lue_entierement():
    """Pleniweb : 9 puissances en Base et 9 en HP/HC, abonnement annuel converti."""
    base = _par_type(_parse(WEB), "BASE")
    hc_hp = _par_type(_parse(WEB), "HC_HP")

    assert [o.power_kva for o in base] == POWERS
    assert [o.subscription_price for o in base] == ABOS
    assert {o.base_price for o in base} == {0.18373, 0.18233}
    assert {o.name for o in base} == {"Pleniweb 1 an"}
    assert {o.valid_from for o in base} == {datetime(2026, 10, 1, tzinfo=UTC)}

    assert [o.power_kva for o in hc_hp] == POWERS
    assert [o.subscription_price for o in hc_hp] == ABOS
    assert {o.hp_price for o in hc_hp} == {0.19648}
    assert {o.hc_price for o in hc_hp} == {0.14669}
    assert all(o.base_price is None for o in hc_hp)


def test_grille_plenifix_lue_entierement():
    """Plenifix : 9 puissances en Base, 8 en HP/HC — le 3 kVA n'a pas de colonne HP/HC."""
    base = _par_type(_parse(FIXE), "BASE")
    hc_hp = _par_type(_parse(FIXE), "HC_HP")

    assert [o.power_kva for o in base] == POWERS
    assert [o.subscription_price for o in base] == ABOS
    assert {o.base_price for o in base} == {0.20659, 0.20497}
    assert {o.name for o in base} == {"Plenifix 1 an"}
    assert {o.valid_from for o in base} == {datetime(2026, 12, 1, tzinfo=UTC)}

    assert [o.power_kva for o in hc_hp] == POWERS[1:]
    assert {o.hp_price for o in hc_hp} == {0.22133}
    assert {o.hc_price for o in hc_hp} == {0.16379}


def test_abonnement_annuel_converti_en_mensuel_ttc():
    """La base publie l'abonnement en €/mois TTC : 174,36 €/an en 3 kVA → 14,53 €."""
    assert round(174.36 / 12, 2) == 14.53
    assert round(681.72 / 12, 2) == 56.81


def test_l_offre_se_deduit_du_titre_et_pas_de_l_url():
    """Un lien personnalisé en base ne doit pas changer l'offre publiée."""
    offers = _parse(WEB, "https://exemple.fr/tarifs/grille.pdf")

    assert {o.name for o in offers} == {"Pleniweb 1 an"}
    assert len(offers) == 18


def test_document_etranger_rejete():
    """Un PDF qui n'est pas une grille Plenitude lève une erreur : source en erreur."""
    etranger = Path(__file__).resolve().parents[2] / "fixtures" / "happe" / "happe_grille.pdf"
    with pytest.raises(ValueError):
        PlenitudePriceScraper()._parse_pdf(etranger.read_bytes(), "https://exemple.fr/x.pdf")


@pytest.mark.asyncio
async def test_fetch_offers_lit_les_deux_sources(monkeypatch):
    """Les deux grilles lues : 35 offres, aucune erreur, `site_read` vrai."""
    monkeypatch.setattr(plenitude_scraper.httpx, "AsyncClient", _client_faux())
    scraper = PlenitudePriceScraper()
    offers = await scraper.fetch_offers()

    # Pleniweb 18 (9 BASE + 9 HC_HP) + Plenifix 17 (9 BASE + 8 HC_HP).
    assert len(offers) == 35
    assert scraper.site_read is True
    assert scraper.errors == []
    assert scraper.used_fallback is False


@pytest.mark.asyncio
async def test_une_source_absente_ne_conclut_pas(monkeypatch):
    """Grille Plenifix inaccessible : Pleniweb lue, sans conclure sur l'absence."""
    statuses = {PlenitudePriceScraper.PLINFIX_1AN_URL: 404}
    monkeypatch.setattr(plenitude_scraper.httpx, "AsyncClient", _client_faux(statuses))
    scraper = PlenitudePriceScraper()
    offers = await scraper.fetch_offers()

    assert len(offers) == 18
    assert {o.name for o in offers} == {"Pleniweb 1 an"}
    assert scraper.site_read is False
    assert len(scraper.errors) == 1
    assert "HTTP 404" in scraper.errors[0]


@pytest.mark.asyncio
async def test_repli_quand_les_deux_sources_tombent(monkeypatch):
    """Repli sur la grille connue : `site_read` reste faux, rien n'est conclu."""
    statuses = {
        PlenitudePriceScraper.PLIENWEB_1AN_URL: 500,
        PlenitudePriceScraper.PLINFIX_1AN_URL: 500,
    }
    monkeypatch.setattr(plenitude_scraper.httpx, "AsyncClient", _client_faux(statuses))
    scraper = PlenitudePriceScraper()
    offers = await scraper.fetch_offers()

    assert scraper.used_fallback is True
    assert scraper.site_read is False
    assert len(scraper.errors) == 2
    assert len(offers) == 1
    assert offers[0].name == "Pleniweb 1 an"
    assert offers[0].subscription_price == pytest.approx(14.53)
    assert offers[0].base_price == pytest.approx(0.18373)
