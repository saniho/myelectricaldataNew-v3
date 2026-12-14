"""Motif de clôture des grilles tarifaires (MED-165)

Revision ID: f1a2b3c4d5e6
Revises: c4e8a1f6d2b9
Create Date: 2026-12-14 11:00:00

Le nettoyage MED-159 ferme les grilles périmées en posant `valid_to` sans trace du motif :
le catalogue ne pouvait pas les distinguer des offres que la passerelle marque expirées.
Colonne nullable, ajoutée en batch (règle MED-65 : même DDL sous SQLite).

Repli : les grilles déjà fermées par le nettoyage — encore actives (`is_active` n'est jamais
réécrit par MED-159) avec une `valid_to` passée, signature que la passerelle ne produit pas
d'elle-même — reçoivent 'auto' pour apparaître dès le premier compteur du catalogue.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "c4e8a1f6d2b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonnes(table: str) -> set[str]:
    """Colonnes réellement présentes : une base SQLite amorcée par create_all a déjà la colonne
    (le schéma vient des modèles, MED-65), et une révision déjà appliquée ne se rejoue pas."""
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "closure_reason" not in _colonnes("energy_offers"):
        with op.batch_alter_table("energy_offers") as batch:
            batch.add_column(sa.Column("closure_reason", sa.String(length=32), nullable=True))

    # Repli des grilles fermées avant MED-165 : actives avec une fin de validité passée.
    # SQLite stocke les dates en ISO UTC ("YYYY-MM-DD HH:MM:SS…") : datetime('now') est aussi en UTC
    # et la comparaison lexicographique des formats ISO se réduit à celle des dates.
    bind = op.get_bind()
    finie = "valid_to < datetime('now')" if bind.dialect.name == "sqlite" else "valid_to < now()"
    bind.execute(
        sa.text(
            "UPDATE energy_offers SET closure_reason = 'auto' "
            "WHERE closure_reason IS NULL AND is_active = 1 "
            f"AND valid_to IS NOT NULL AND {finie}"
        )
    )


def downgrade() -> None:
    if "closure_reason" in _colonnes("energy_offers"):
        with op.batch_alter_table("energy_offers") as batch:
            batch.drop_column("closure_reason")
