"""Complément de l'audit MED-165 : fermeture des grilles oubliées, tous types

Revision ID: e7f8a9b0c1d2
Revises: c4d5e6f7a8b9
Create Date: 2026-12-21 10:00:00

La migration d'audit ``b3c4d5e6f7a8`` ne ciblait que ``(name, offer_type='BASE')`` :
les grilles **HC_HP**, **SEASONAL** et **HC_NUIT_WEEKEND** des mêmes offres retirées
sont restées ouvertes (par exemple les 31 grilles HC/HP de TotalEnergies « Access »,
les 36 grilles « FlexiWatt » d'Enercoop). De plus, certains noms d'Ekwateur
étaient écrits « Électricité 100% verte fixe/variable » / « Électricité verte Europe/
France » alors que la base contient quatre lignes distinctes : ces fermetures n'ont
jamais matché.

Cette migration rejoue les verdicts **déjà prononcés** au 2026-12-16 (lots 1 et 3 de
l'issue #1) en ciblant le **produit** (fournisseur + nom), tous types tarifaires et
variantes promotionnelles confondus (-4%, -8%, -21,5%), plus la famille
« Électricité Stable » d'ALPIQ (verdict du 2026-12-21 : la seule grille publiée sur
particuliers.alpiq.fr est « Électricité Sérénité », valable du 01/11/2026 — les fiches
Stable/Horizon sont des documents hérités).

Hors périmètre (verdict « ne jamais fermer » de l'audit) : Ekwateur « Voiture
Électrique » et « Électricité verte - Prix fixe », TotalEnergies « Spéciale Electricité »
et « Verte Fixe Electricité », Priméo (40 grilles), et le lot 2 (TotalEnergies
« Essentielle » / « Verte Fixe ») confié à la règle automatique de retrait.

Fermeture sans désactivation (règle MED-165 : ``is_active`` intact), motif
``withdrawn`` (« retirées du site ») pour les offres retirées et ``superseded``
(« remplacées ») pour les zombies de renommage. L'``UPDATE`` est idempotent
(``valid_to IS NULL``) et limité au fournisseur + nom exact : une contribution
utilisateur ou une grille plus récente n'est pas touchée.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7f8a9b0c1d2"
down_revision: str | None = "c4d5e6f7a8b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Offres retirées du site (audit lot 1 du 2026-12-16, tous types tarifaires).
# ALPIQ « Électricité Stable » : verdict du 2026-12-21 (voir docstring).
OFFRES_RETIREES: tuple[tuple[str, str], ...] = (
    ("TotalEnergies", "Access"),
    ("TotalEnergies", "Fixe 2 ans Electricité"),
    ("TotalEnergies", "Standard Fixe Electricité"),
    ("TotalEnergies", "Online (ancienne offre)"),
    ("ALPIQ", "Électricité Eco"),
    ("ALPIQ", "Électricité Horizon"),
    ("ALPIQ", "Électricité Stable"),
    ("ALPIQ", "Électricité Stable -8%"),
    ("ALPIQ", "Électricité Stable -21,5%"),
)

# Zombies de renommage (audit lot 3 du 2026-12-16) : l'ancien nom n'est plus vendu,
# le produit vit sous un nouveau nom déjà produit par le scraper.
OFFRES_RENOMMEES: tuple[tuple[str, str], ...] = (
    # Enercoop : « FlexiWatt » → « Flexi Watt », « BasicWatt » → « Basic Watt »
    ("Enercoop", "BasicWatt"),
    ("Enercoop", "FlexiWatt"),
    ("Enercoop", "FlexiWatt 2 saisons"),
    ("Enercoop", "FlexiWatt 2 saisons + Pointe Mobile"),
    ("Enercoop", "FlexiWatt Nuit & Week-end"),
    # Ekwateur : noms réellement en base (quatre lignes, pas deux)
    ("Ekwateur", "Electricité 100% verte fixe"),
    ("Ekwateur", "Electricité 100% verte variable"),
    ("Ekwateur", "Électricité verte Europe"),
    ("Ekwateur", "Électricité verte France"),
    # Octopus : « Eco-conso Fixe » / « Eco fixe » → OctoEco (variante HC/HP comprise).
    # « Eco Fixe HPHC » (36 grilles) n'est PAS listé dans l'issue #1 → hors périmètre.
    ("Octopus", "Eco-conso Fixe"),
    ("Octopus", "Eco Fixe Base"),
    # ALPIQ : « Électricité Référence » → « Électricité Sérénité »
    ("ALPIQ", "Électricité Référence"),
    ("ALPIQ", "Électricité Référence -4%"),
)


def _predicats(lignes: tuple[tuple[str, str], ...]) -> str:
    # Fournisseur + nom exact, SANS filtre offer_type : c'est précisément le correctif.
    # Le fournisseur est dans le prédicat lui-même (pas de filtre global) pour qu'une
    # ligne homonyme d'un autre fournisseur ne soit jamais touchée.
    return " OR ".join(
        "(name = '" + nom.replace("'", "''") + "' AND provider_id IN "
        "(SELECT id FROM energy_providers WHERE name = '" + prov.replace("'", "''") + "'))"
        for prov, nom in lignes
    )


def _requete(motif: str, lignes: tuple[tuple[str, str], ...], horodatage: str) -> str:
    return (
        "UPDATE energy_offers SET valid_to = " + horodatage + ", closure_reason = '" + motif + "' "
        "WHERE valid_to IS NULL "
        "AND (" + _predicats(lignes) + ")"
    )


# Horodatage fixe des fermetures : le downgrade ne rouvre que les lignes fermées par
# CETTE migration (et non celles de l'audit b3c4d5e6f7a8 ni celles de la règle
# automatique). Équivalent SQLite / PostgreSQL du format ISO UTC.
HORODATAGE_SQLITE = "'2026-12-21 09:00:00'"
HORODATAGE_POSTGRES = "'2026-12-21 09:00:00+00'"


def upgrade() -> None:
    bind = op.get_bind()

    # SQLite stocke les dates en ISO UTC ("YYYY-MM-DD HH:MM:SS…") cf. migration
    # f1a2b3c4d5e6 ; PostgreSQL reçoit un littéral timestamptz.
    horodatage = HORODATAGE_SQLITE if bind.dialect.name == "sqlite" else HORODATAGE_POSTGRES

    bind.execute(sa.text(_requete("withdrawn", OFFRES_RETIREES, horodatage)))
    bind.execute(sa.text(_requete("superseded", OFFRES_RENOMMEES, horodatage)))


def downgrade() -> None:
    bind = op.get_bind()

    # Rouvre exactement les lignes fermées par cette migration (motif + horodatage +
    # fournisseur + nom) : celles de l'audit du 16/12 et de la règle automatique restent
    # fermées.
    horodatage = HORODATAGE_SQLITE if bind.dialect.name == "sqlite" else HORODATAGE_POSTGRES
    for motif, lignes in (
        ("withdrawn", OFFRES_RETIREES),
        ("superseded", OFFRES_RENOMMEES),
    ):
        bind.execute(
            sa.text(
                "UPDATE energy_offers SET valid_to = NULL, closure_reason = NULL "
                "WHERE closure_reason = '" + motif + "' "
                "AND valid_to = " + horodatage + " "
                "AND (" + _predicats(lignes) + ")"
            )
        )
