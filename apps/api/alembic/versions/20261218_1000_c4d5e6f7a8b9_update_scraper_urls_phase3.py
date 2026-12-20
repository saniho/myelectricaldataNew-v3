"""Mise à jour des sources de scraping Phase 3 (MED-166)

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-12-18 10:00:00

Les scrapers TotalEnergies, ALPIQ et Ekwateur ont été repointés vers les offres
réellement commercialisées en décembre 2026. Comme les URLs stockées dans
``energy_providers.scraper_urls`` priment sur les URLs par défaut du code, cette
migration met à jour les valeurs par défaut restées en base :

- **TotalEnergies** : les deux anciennes grilles (Essentielle, Verte Fixe) sont
  remplacées par les quatre grilles PDF actuelles (Fixe 3 ans, Heures Eco,
  Heures Eco+, Charge'Heures).
- **ALPIQ** : l'ancienne grille ``PRIX_STABLE_18.pdf`` est retirée ; seule la
  grille ``gtr_elec_part.pdf`` (offre Électricité Sérénité) reste.
- **Ekwateur** : l'ancienne page prix (sans prix ni offres actuelles) est
  remplacée par la page officielle des offres ``/electricite-verte/``.

Chaque réécriture n'a lieu que si la valeur en base correspond encore à l'ancien
défaut (motif des anciennes URLs) : une personnalisation administrateur n'est pas
écrasée. L'``UPDATE`` est idempotente et compatible SQLite/PostgreSQL (littéral
JSON inline, comme la migration ``d4e5f6a7b8c9``).
"""

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TE_BASE = (
    "https://www.totalenergies.fr/fileadmin/Digital/Groupe/PDF/Documents_contractuels/"
    "Particuliers/Tarifs_TotalEnergies/fr/"
)
TE_OLD_ESSENTIELLE = (
    "https://www.totalenergies.fr/fileadmin/Digital/Documents-contractuels/GT/"
    "grille-tarifaire-offre-essentielle-souscrite-a-partir-du-03-03-2022-particuliers.pdf"
)
TE_OLD_VERTE = (
    "https://www.totalenergies.fr/fileadmin/Digital/Documents-contractuels/GT/"
    "grille-tarifaire-verte-fixe-particuliers.pdf"
)
TE_NEW_URLS = [
    TE_BASE + "grille-tarifaire-fixe-3ans-particuliers.pdf",
    TE_BASE + "grille-tarifaire-heures-eco-particuliers.pdf",
    TE_BASE + "grille-tarifaire-heures-eco-plus-particuliers.pdf",
    TE_BASE + "grille-tarifaire-charge-heures-particuliers.pdf",
]

ALPIQ_OLD_URL = (
    "https://particuliers.alpiq.fr/grille-tarifaire/particuliers/PRIX_STABLE_18.pdf"
)
ALPIQ_NEW_URL = (
    "https://particuliers.alpiq.fr/grille-tarifaire/particuliers/gtr_elec_part.pdf"
)

EKWATEUR_OLD_URL = (
    "https://ekwateur.fr/prix-kwh-electricite-abonnement-ekwateur/"
)
EKWATEUR_NEW_URL = "https://ekwateur.fr/electricite-verte/"


def _json_literal(urls: list[str]) -> str:
    return json.dumps(urls).replace("'", "''")


def upgrade() -> None:
    bind = op.get_bind()

    # TotalEnergies : réécrit seulement si les deux anciennes grilles sont encore là.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal(TE_NEW_URLS)
            + "' WHERE name = 'TotalEnergies'"
            " AND scraper_urls LIKE '%"
            + TE_OLD_VERTE.split("/")[-1]
            + "%'"
            " AND scraper_urls LIKE '%grille-tarifaire-offre-essentielle%'"
        )
    )

    # ALPIQ : retire l'ancienne grille Stable si elle est encore configurée.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal([ALPIQ_NEW_URL])
            + "' WHERE name = 'ALPIQ'"
            " AND scraper_urls LIKE '%"
            + ALPIQ_OLD_URL.split("/")[-1]
            + "%'"
        )
    )

    # Ekwateur : pointe vers la page des offres si l'ancienne page prix est configurée.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal([EKWATEUR_NEW_URL])
            + "' WHERE name = 'Ekwateur'"
            " AND scraper_urls LIKE '%"
            + EKWATEUR_OLD_URL.rstrip("/").split("/")[-1]
            + "%'"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal([TE_OLD_ESSENTIELLE, TE_OLD_VERTE])
            + "' WHERE name = 'TotalEnergies'"
            " AND scraper_urls = '"
            + _json_literal(TE_NEW_URLS)
            + "'"
        )
    )

    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal([ALPIQ_OLD_URL, ALPIQ_NEW_URL])
            + "' WHERE name = 'ALPIQ'"
            " AND scraper_urls = '"
            + _json_literal([ALPIQ_NEW_URL])
            + "'"
        )
    )

    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json_literal([EKWATEUR_OLD_URL])
            + "' WHERE name = 'Ekwateur'"
            " AND scraper_urls = '"
            + _json_literal([EKWATEUR_NEW_URL])
            + "'"
        )
    )
