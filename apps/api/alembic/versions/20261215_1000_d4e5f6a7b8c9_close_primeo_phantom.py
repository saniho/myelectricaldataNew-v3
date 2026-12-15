"""Clôture de l'offre fantôme Priméo « Fixe -20% » (MED-165)

Revision ID: d4e5f6a7b8c9
Revises: f1a2b3c4d5e6
Create Date: 2026-12-15 10:00:00

Le scraper Priméo relisait une grille retirée du site (HTTP 404) et retombait sur
des prix codés en dur : chaque rafraîchissement régénérait 17 lignes « Fixe -20% »
avec les prix de 2025, alors que le site ne vend plus qu'« Offre Fixe Sereine »
(applicable depuis le 04/11/2026). Le scraper ne fabrique plus d'offre à partir de
valeurs codées en dur ; ces lignes sont fermées ici comme remplacées
(``closure_reason = 'superseded'``), sans toucher ``is_active`` (règle MED-165) :
l'historique est conservé et le catalogue n'affiche plus l'offre retirée.

Le prédicat est volontairement étroit (fournisseur Priméo + nom exact + description
propre au scraper) : une contribution utilisateur portant le même nom n'est pas
touchée. L'`UPDATE` est idempotent (``valid_to IS NULL``).

L'URL de scraping en base pointe aussi vers la grille morte : elle est remplacée
par la grille en vigueur — mais uniquement si elle n'a pas été personnalisée
entre-temps (on ne réécrit que l'URL retirée).
"""

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

URL_MORTE = "https://particuliers.primeo-energie.fr/wp-content/uploads/GT-Offre-Fixe-20_.pdf"
URL_GRILLE = "https://particuliers.primeo-energie.fr/wp-content/uploads/GT-FD_Offre-Fixe-Sereine.pdf"
# Apostrophe doublée : littéral SQL (« jusqu''au »), pas du Python.
DESCRIPTION_FANTOME = "Prix bloqué jusqu''au 31/12/2026%"


def upgrade() -> None:
    bind = op.get_bind()

    # URL de scraping : réécrite seulement si elle pointe encore vers la grille retirée.
    # Littéral JSON inline (et non paramétré) : passé en inconnu, il est converti en
    # json/jsonb sous PostgreSQL comme en texte sous SQLite, format stocké à l'identique.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + json.dumps([URL_GRILLE])
            + "' WHERE name = 'Priméo Énergie' AND scraper_urls LIKE '%"
            + URL_MORTE.split("/")[-1]
            + "%'"
        )
    )

    # Clôture des lignes fantômes : SQLite stocke les dates en ISO UTC
    # ("YYYY-MM-DD HH:MM:SS…"), datetime('now') est aussi en UTC (comparaison
    # lexicographique des formats ISO, cf. migration f1a2b3c4d5e6).
    maintenant = "datetime('now')" if bind.dialect.name == "sqlite" else "now()"
    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = "
            + maintenant
            + ", closure_reason = 'superseded' "
            "WHERE name = 'Fixe -20%' AND valid_to IS NULL "
            "AND description LIKE '" + DESCRIPTION_FANTOME + "' "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Priméo Énergie')"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = NULL, closure_reason = NULL "
            "WHERE name = 'Fixe -20%' AND closure_reason = 'superseded' "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Priméo Énergie')"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + json.dumps([URL_MORTE])
            + "' WHERE name = 'Priméo Énergie' AND scraper_urls LIKE '%"
            + URL_GRILLE.split("/")[-1]
            + "%'"
        )
    )
