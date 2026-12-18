"""Clôture des offres retirées du site (MED-165)

Revision ID: b3c4d5e6f7a8
Revises: f7a8b9c0d1e2
Create Date: 2026-12-16 12:00:00

Règle de fermeture (décision du 2026-12-15) : une offre est fermée si elle n'est
plus disponible sur le site du fournisseur, ou si la date de fin de souscription
annoncée dans ses conditions est dépassée.

Audit du 2026-12-16 des 11 fournisseurs scrapeables (scraping comparé aux lignes
ouvertes en base, puis vérification manuelle de chaque ligne présumée absente sur
le site officiel du fournisseur) :

- **EDF « Tempo »** : l'offre Tempo autonome n'existe plus comme produit distinct —
  l'option Tempo est désormais rattachée à l'offre Tarif Bleu (grille `tarif bleu
  [TEMPO]` produite par le scraper). Les 8 grilles (6 à 36 kVA, type TEMPO) n'étant
  plus vendues sous un nom propre, elles sont fermées.
- **Octopus « UFC 2025 »** : l'opération groupe UFC Que Choisir 2025 est
  officiellement terminée (clôture le 20/12/2025, page octopusenergy.fr/ufc-que-choisir
  « L'opération … est officiellement terminée »), aucune édition 2026. Les 10 grilles
  (3 à 36 kVA, type BASE) sont fermées.

Toutes les autres lignes présumées absentes de l'audit ont été revérifiées sur site
et sont encore vendues (renommées ou options d'un produit courant) : aucune autre
fermeture.

Ces lignes n'ayant jamais été produites par un scraping réussi depuis la table
`offer_sightings` (migration f7a8b9c0d1e2), la règle automatique ne peut pas les
fermer seule : cette migration fait le travail une fois. Fermeture sans désactivation
(règle MED-165 : `is_active` intact), motif ``withdrawn`` (« retirées du site » au
catalogue). L'`UPDATE` est idempotent (``valid_to IS NULL``) et limité au
fournisseur + nom exact + type exact : une contribution utilisateur portant le même
nom n'est pas touchée.

En outre, ce sont aussi fermées les lignes du **Lot 1** restant (TotalEnergies 4 lignes
+ ALPIQ 2 lignes) et les **zombies de renommage** (Lot 3) déjà identifiées.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, None] = "f7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (fournisseur, nom exact, type exact) des lignes confirmées retirées le 2026-12-16.
OFFRES_RETIREES = (
    ("EDF", "Tempo", "TEMPO"),
    ("Octopus", "UFC 2025", "BASE"),
)

# Lot 1 : retirées confirmées (jamais produites par un scraping réussi)
# - TotalEnergies : 4 lignes (Access, Fixe 2 ans Electricité, Standard Fixe Electricité, Online ancienne)
# - ALPIQ : 2 lignes (Électricité Eco, Électricité Horizon)
OFFRES_LOT1: tuple[tuple[str, str, str], ...] = (
    ("TotalEnergies", "Access", "BASE"),
    ("TotalEnergies", "Fixe 2 ans Electricité", "BASE"),
    ("TotalEnergies", "Standard Fixe Electricité", "BASE"),
    ("TotalEnergies", "Online (ancienne offre)", "BASE"),
    ("ALPIQ", "Électricité Eco", "BASE"),
    ("ALPIQ", "Électricité Horizon", "BASE"),
)

# Lot 3 : zombies de renommage (ancien nom → nouvelle grille déjà vendue)
OFFRES_LOT3: tuple[tuple[str, str, str], ...] = (
    # Enercoop
    ("Enercoop", "BasicWatt", "BASE"),
    ("Enercoop", "FlexiWatt", "BASE"),
    ("Enercoop", "FlexiWatt 2 saisons", "BASE"),
    ("Enercoop", "FlexiWatt 2 saisons + Pointe Mobile", "BASE"),
    ("Enercoop", "FlexiWatt Nuit & Week-end", "BASE"),
    # Ekwateur
    ("Ekwateur", "Électricité 100% verte fixe/variable", "BASE"),
    ("Ekwateur", "Électricité verte Europe/France", "BASE"),
    # Octopus
    ("Octopus", "Eco-conso Fixe", "BASE"),
    ("Octopus", "Eco Fixe Base", "BASE"),
    # ALPIQ
    ("ALPIQ", "Électricité Référence", "BASE"),
)


def _predicats() -> str:
    return " OR ".join(
        "(name = '" + nom.replace("'", "''") + "' AND offer_type = '" + typ + "')"
        for _, nom, typ in OFFRES_RETIREES
    )


def _fournisseurs() -> str:
    return ", ".join(
        "'" + nom.replace("'", "''") + "'" for nom in {f for f, _, _ in OFFRES_RETIREES}
    )


def _predicats_lot1() -> str:
    return " OR ".join(
        "(name = '" + nom.replace("'", "''") + "' AND offer_type = '" + typ + "')"
        for _, nom, typ in OFFRES_LOT1
    )


def _fournisseurs_lot1() -> str:
    return ", ".join(
        "'" + nom.replace("'", "''") + "'" for nom, _, _ in OFFRES_LOT1
    )


def _predicats_lot3() -> str:
    return " OR ".join(
        "(name = '" + nom.replace("'", "''") + "' AND offer_type = '" + typ + "')"
        for _, nom, typ in OFFRES_LOT3
    )


def _fournisseurs_lot3() -> str:
    return ", ".join(
        "'" + nom.replace("'", "''") + "'" for nom, _, _ in OFFRES_LOT3
    )


def upgrade() -> None:
    bind = op.get_bind()

    # SQLite stocke les dates en ISO UTC ("YYYY-MM-DD HH:MM:SS…"), datetime('now')
    # est aussi en UTC (comparaison lexicographique cf. migration f1a2b3c4d5e6).
    maintenant = "datetime('now')" if bind.dialect.name == "sqlite" else "now()"

    # Jointure des prédicats existants + Lot 1 + Lot 3
    tous_predicats = _predicats() + " OR " + _predicats_lot1() + " OR " + _predicats_lot3()
    tous_fournisseurs = _fournisseurs() + ", " + _fournisseurs_lot1() + ", " + _fournisseurs_lot3()

    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = "
            + maintenant
            + ", closure_reason = 'withdrawn' "
            "WHERE valid_to IS NULL "
            "AND (" + tous_predicats + ") "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name IN ("
            + tous_fournisseurs + "))"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()

    # In dowgrade, we reopen ALL withdrawn offers from this migration
    # by matching the same combined predicates
    tous_predicats_downgrade = _predicats() + " OR " + _predicats_lot1() + " OR " + _predicats_lot3()
    tous_fournisseurs_downgrade = _fournisseurs() + ", " + _fournisseurs_lot1() + ", " + _fournisseurs_lot3()

    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = NULL, closure_reason = NULL "
            "WHERE closure_reason = 'withdrawn' "
            "AND (" + tous_predicats_downgrade + ") "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name IN ("
            + tous_fournisseurs_downgrade + "))"
        )
    )
