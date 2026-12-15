"""Clôture des offres Priméo retirées de la commercialisation (MED-165)

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-15 12:00:00

Règle de fermeture (décision du 2026-12-15) : une offre est fermée si elle n'est
plus disponible sur le site du fournisseur, ou si la date de fin de souscription
annoncée dans ses conditions est dépassée.

Le site Priméo ne commercialise plus qu'« Offre Fixe Sereine » (accueil, pages,
CGV, tunnel de souscription) : les trois lignes restantes n'y sont référencées
nulle part et aucun scraper ne les produit plus (derniers relevés : Essentielle
au 08/10/2026, Fidélité et Fixe ECO au 05/02/2026). Aucune date de fin de
souscription n'existe dans leurs documents (grilles, fiches descriptives, CGV) :
le critère retenu est donc la non-disponibilité sur le site.

- « Fixe Eco -15% » : ses deux grilles PDF sont retirées (HTTP 404), aucune URL
  de remplacement sur le site.
- « Essentielle Verte » et « Fidélité Verte » : grilles encore téléchargeables
  (200) mais sans référencement commercial.

Fermeture sans désactivation (règle MED-165 : `is_active` intact), motif
``withdrawn`` (« retirées du site » au catalogue). Contrairement à l'offre
fantôme « Fixe -20% », rien ne régénère ces lignes : aucune migration de
réouverture n'est nécessaire au prochain rafraîchissement. L'`UPDATE` est
idempotent (``valid_to IS NULL``) et limité au fournisseur Priméo + noms
exacts : une contribution utilisateur portant le même nom n'est pas touchée.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Lignes Priméo absentes du site (noms exacts en base).
OFFRES_RETIREES = ("Essentielle Verte", "Fidélité Verte", "Fixe Eco -15%")


def _in_clause() -> str:
    return ", ".join("'" + nom.replace("'", "''") + "'" for nom in OFFRES_RETIREES)


def upgrade() -> None:
    bind = op.get_bind()

    # SQLite stocke les dates en ISO UTC ("YYYY-MM-DD HH:MM:SS…"), datetime('now')
    # est aussi en UTC (comparaison lexicographique cf. migration f1a2b3c4d5e6).
    maintenant = "datetime('now')" if bind.dialect.name == "sqlite" else "now()"
    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = "
            + maintenant
            + ", closure_reason = 'withdrawn' "
            "WHERE valid_to IS NULL "
            "AND name IN (" + _in_clause() + ") "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Priméo Énergie')"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = NULL, closure_reason = NULL "
            "WHERE closure_reason = 'withdrawn' "
            "AND name IN (" + _in_clause() + ") "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Priméo Énergie')"
        )
    )
