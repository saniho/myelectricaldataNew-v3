"""OHM : les grilles tarifaires PDF sont lues sans OCR (issue #1, phase 4).

Les échantillons sont les documents publics d'ohm-energie.com (prix TTC, en centimes
d'euros) : le test vérifie le découpage des colonnes, le typage de l'offre et le refus
d'une grille dont la page tableau est rasterisée.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.services.price_scrapers.ohm_scraper import (
    GROUP_TYPES,
    OHMPriceScraper,
    _month_keys,
    _name_from_slug,
    _price_fields,
    _seasonal_mapping,
    _slug_of,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "ohm"


def _parse(slug: str) -> dict:
    """Extrait un échantillon de la base de tests."""
    content = (FIXTURES / f"{slug}.pdf").read_bytes()
    url = f"https://ohm-energie.com/grilles/elec/2026/08/{slug}.pdf"
    return OHMPriceScraper()._parse_pdf(content, slug, url)


def _lignes(result: dict, offer_type: str) -> list:
    return sorted(
        (offer for offer in result["offers"] if offer.offer_type == offer_type),
        key=lambda offer: offer.power_kva,
    )


@pytest.mark.asyncio
async def test_la_grille_classique_lit_base_et_heures_creuses():
    """Une colonne = BASE, deux colonnes = HC_HP ; les cellules fusionnées sont réparties."""
    result = _parse("ELEC-Classique")

    assert result["types"] == {"BASE", "HC_HP"}
    assert await OHMPriceScraper().validate_data(result["offers"]) is True

    base = _lignes(result, "BASE")
    assert [offer.power_kva for offer in base] == list(range(3, 37))
    assert base[0].subscription_price == pytest.approx(11.04)
    assert base[-1].subscription_price == pytest.approx(49.13)
    # Blocs de puissances : 20,01 cts jusqu'à 8 kVA puis 19,85 cts
    assert base[0].base_price == pytest.approx(0.2001)
    assert base[5].base_price == pytest.approx(0.2001)
    assert base[6].base_price == pytest.approx(0.1985)
    assert base[-1].base_price == pytest.approx(0.1985)

    hc_hp = _lignes(result, "HC_HP")
    assert [offer.power_kva for offer in hc_hp] == list(range(4, 37))
    assert hc_hp[0].hp_price == pytest.approx(0.2142)
    assert hc_hp[0].hc_price == pytest.approx(0.1589)
    assert all(offer.base_price is None for offer in hc_hp)


@pytest.mark.asyncio
async def test_la_grille_weekend_publie_le_tarif_du_weekend():
    """Trois colonnes = HC_NUIT_WEEKEND : la troisième est le tarif week-end."""
    result = _parse("ELEC-weekend_fixe")

    assert result["types"] == {"HC_NUIT_WEEKEND"}
    assert await OHMPriceScraper().validate_data(result["offers"]) is True

    lignes = _lignes(result, "HC_NUIT_WEEKEND")
    assert [offer.power_kva for offer in lignes] == list(range(3, 37))
    assert lignes[0].subscription_price == pytest.approx(12.46)
    assert lignes[0].hp_price == pytest.approx(0.2650)
    assert lignes[0].hc_price == pytest.approx(0.1737)
    assert lignes[0].hp_price_weekend == pytest.approx(0.1737)
    assert lignes[0].hc_price_weekend == pytest.approx(0.1737)
    assert lignes[0].base_price is None


@pytest.mark.asyncio
async def test_la_grille_saisons_lit_hiver_puis_ete_hp_puis_hc():
    """Quatre colonnes = SEASONAL, ordre relu dans les en-têtes de colonnes."""
    result = _parse("ELEC-OhmSaisons")

    assert result["types"] == {"SEASONAL"}
    assert await OHMPriceScraper().validate_data(result["offers"]) is True

    lignes = _lignes(result, "SEASONAL")
    assert [offer.power_kva for offer in lignes] == list(range(3, 37))
    assert lignes[0].subscription_price == pytest.approx(12.80)
    assert lignes[0].hp_price_winter == pytest.approx(0.2887)
    assert lignes[0].hc_price_winter == pytest.approx(0.2167)
    assert lignes[0].hp_price_summer == pytest.approx(0.2059)
    assert lignes[0].hc_price_summer == pytest.approx(0.1567)


def test_une_grille_rasterisee_ne_produit_aucune_offre():
    """La grille 2027 d'OHM Saisons a son tableau en image : rien à extraire, sans OCR."""
    result = _parse("ELEC-OhmSaisons_2027")

    assert result["offers"] == []
    assert result["types"] == set()


def test_un_slug_inconnu_derive_son_nom():
    assert _slug_of("https://ohm-energie.com/grilles/elec/2026/08/ELEC-Classique.pdf") == "ELEC-Classique"
    assert _name_from_slug("ELEC-Nouvelle_Offre") == "Nouvelle Offre"
    assert _name_from_slug("ELEC-Prix_Reserve") == "Prix Reserve"


def test_le_sondage_part_du_mois_courant_vers_le_passe():
    keys = _month_keys(24)
    assert len(keys) == 24
    assert len(set(keys)) == 24
    # Du plus récent au plus ancien, sans trou dans la séquence
    assert keys == sorted(keys, reverse=True)
    assert keys[0][:4] == str(datetime.now(UTC).year)


def test_le_type_doffre_depend_du_nombre_de_colonnes():
    assert GROUP_TYPES == {
        1: "BASE",
        2: "HC_HP",
        3: "HC_NUIT_WEEKEND",
        4: "SEASONAL",
    }


def test_une_grille_incomplete_est_refusee():
    """Des prix hors bornes (ou nuls) invalident la grille plutôt que d'être publiés."""
    assert _price_fields("BASE", []) is None
    assert _price_fields("HC_HP", [21.42]) is None
    assert _price_fields("HC_NUIT_WEEKEND", [26.5, 17.37]) is None
    assert _price_fields("SEASONAL", [28.87, 21.67, 20.59]) is None


def test_lordre_des_colonnes_saisonniere_sans_entete_repli_sur_la_publication():
    assert _seasonal_mapping([]) == (
        "hp_price_winter",
        "hc_price_winter",
        "hp_price_summer",
        "hc_price_summer",
    )
    # En-têtes lisibles : chaque saison se lit sur sa paire HP/HC
    assert _seasonal_mapping(["Pleines", "Creuses", "Pleines", "Creuses"]) == (
        "hp_price_winter",
        "hc_price_winter",
        "hp_price_summer",
        "hc_price_summer",
    )
