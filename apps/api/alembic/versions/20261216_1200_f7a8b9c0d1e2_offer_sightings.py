"""MED-165 : table offer_sightings — détection automatique des offres retirées du site.

Une ligne de produit (`offer_line` + `offer_type`) vue lors d'un scraping réussi est
trackée ici. Si elle disparaît du site pendant 3 passages consécutifs, les grilles de
la ligne sont fermées avec `closure_reason="withdrawn"` ; si elle réapparaît, elle est
réactivée (compteur remis à zéro).

Les lignes jamais vues par un scraper (contributions utilisateur, grilles de la
passerelle, produits d'une ancienne version du scraper) n'ont pas de sighting et ne
peuvent donc jamais être fermées par cette règle.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "f7a8b9c0d1e2"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Rejouable : une base SQLite amorcée par create_all a déjà la table (les tests de
    # migration rebasculent alembic_version en arrière puis rejouent jusqu'à la tête).
    if sa.inspect(op.get_bind()).has_table("offer_sightings"):
        return
    op.create_table(
        "offer_sightings",
        sa.Column("provider_id", sa.String(36), nullable=False),
        sa.Column("offer_line", sa.String(255), nullable=False),
        sa.Column("offer_type", sa.String(50), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("miss_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("first_missed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_missed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["provider_id"], ["energy_providers.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("provider_id", "offer_line", "offer_type"),
    )


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("offer_sightings"):
        op.drop_table("offer_sightings")
