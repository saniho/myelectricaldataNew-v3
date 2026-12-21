"""Phase 4 (issue #1) : sources cassées réparées + marque Vattenfall retirée

Revision ID: f8a9b0c1d2e3
Revises: e7f8a9b0c1d2
Create Date: 2026-12-21 11:00:00

État constaté le 2026-12-21 : trois fournisseurs rafraîchis quotidiennement ne
prouvaient plus rien de leur site, donc **aucune fermeture automatique** ne pouvait
les toucher (règle MED-165, drapeau ``site_read``) :

- **Enercoop** : l'annexe tarifaire ``29227207696786`` renvoie HTTP 404 et le host
  nu ``faq.enercoop.fr`` n'a plus d'enregistrement DNS (seul ``www.faq.enercoop.fr``,
  CNAME ``enercoop.zendesk.com``, résout). Le scraper basculait sur son repli
  embarqué à chaque passage → 0 ``offer_sightings``.
- **Octopus** : la page HelloWatt ``/fournisseurs/octopus-energy/eco-conso`` renvoie
  HTTP 404 (l'offre s'appelle désormais « OctoEco Fixe ») → lecture partielle,
  ``site_read`` toujours faux.
- **Vattenfall** : plus aucun site ni grille. La marque a cessé de vendre en France
  le **01/07/2026** (cession signée le 13/02/2026, autorisée par l'Autorité de la
  concurrence le 09/03/2026 — décision 26-DCC-66, publiée au JO le 25/03/2026) :
  Vattenfall Energies SA est devenue Alterna Energie France et
  ``www.vattenfall.fr`` redirige intégralement (301) vers ``www.alterna-energie.fr``.
  Ses 18 grilles ouvertes (« Électricité Verte Équilibre », BASE et HC_HP) n'ont
  jamais été lues en direct (0 ``offer_sightings``) : la règle automatique ne les
  aurait jamais fermées.

Cette migration fait deux choses, toutes deux idempotentes :

1. **Repointe les sources vivantes** dans ``energy_providers.scraper_urls`` (les
   URLs en base priment sur les défauts du code) : Enercoop → nouvelle annexe
   ``37607556170770``, Octopus → page ``octo-eco-fixe``. Chaque réécriture n'a lieu
   que si l'ancienne valeur y est encore (une personnalisation administrateur n'est
   pas écrasée), comme la migration ``c4d5e6f7a8b9``.
2. **Ferme les 18 grilles Vattenfall** en ``withdrawn`` (« retirées du site »),
   ``is_active`` intact (règle MED-165), horodatage fixe pour un ``downgrade``
   précis ; et vide ``scraper_urls`` du fournisseur puisque plus rien n'est à
   rafraîchir (le scraper ``VattenfallScraper`` a été supprimé et le fournisseur
   retiré de ``PriceUpdateService.SCRAPERS``).

Hors périmètre : les autres fournisseurs (dont Ekwateur, Mint et Alterna, qui ont
suspendu leurs souscriptions début novembre 2026 mais publient encore leurs
grilles — leur site reste lu avec succès, la règle automatique s'en occupe).
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f8a9b0c1d2e3"
down_revision: str | None = "e7f8a9b0c1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- Anciennes / nouvelles sources (les valeurs en base priment sur le code) ---
ENERCOOP_ANCIEN = "https://www.faq.enercoop.fr/hc/fr/article_attachments/29227207696786"
ENERCOOP_NOUVEAU = "https://www.faq.enercoop.fr/hc/fr/article_attachments/37607556170770"

OCTOPUS_ANCIEN = "https://www.hellowatt.fr/fournisseurs/octopus-energy/eco-conso"
OCTOPUS_NOUVEAU = "https://www.hellowatt.fr/fournisseurs/octopus-energy/octo-eco-fixe"

# Horodatage fixe des fermetures Vattenfall : le downgrade ne rouvre que les lignes
# fermées par CETTE migration (motif + horodatage + fournisseur), jamais celles de
# l'audit du 16/12, du complément e7f8a9b0c1d2 ou de la règle automatique.
HORODATAGE_SQLITE = "'2026-12-21 11:00:00'"
HORODATAGE_POSTGRES = "'2026-12-21 11:00:00+00'"


def _json(urls: list[str]) -> str:
    """Littéral JSON inline (SQL) — même astuce que c4d5e6f7a8b9, compatible SQLite/PG."""
    return json.dumps(urls).replace("'", "''")


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Enercoop : l'annexe 404 / host DNS mort → nouvelle annexe (tarifs 01/08/2026).
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '" + _json([ENERCOOP_NOUVEAU]) + "' WHERE name = 'Enercoop'"
            " AND scraper_urls LIKE '%" + ENERCOOP_ANCIEN.split("/")[-1] + "%'"
        )
    )

    # 2. Octopus : page HelloWatt « eco-conso » retirée (404) → page « OctoEco Fixe ».
    #    L'URL « eco-saison » de la même liste est conservée telle quelle.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = REPLACE(scraper_urls, '"
            + OCTOPUS_ANCIEN
            + "', '"
            + OCTOPUS_NOUVEAU
            + "') WHERE name = 'Octopus'"
            " AND scraper_urls LIKE '%" + OCTOPUS_ANCIEN + "%'"
        )
    )

    # 3. Vattenfall : marque retirée du marché français (voir docstring) → plus aucune
    #    source à rafraîchir.
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = NULL WHERE name = 'Vattenfall' AND scraper_urls IS NOT NULL"
        )
    )

    # 4. Fermeture des 18 grilles Vattenfall encore ouvertes (toutes types tarifaires,
    #    tous noms confondus : le fournisseur entier a disparu).
    horodatage = HORODATAGE_SQLITE if bind.dialect.name == "sqlite" else HORODATAGE_POSTGRES
    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = " + horodatage + ", closure_reason = 'withdrawn' "
            "WHERE valid_to IS NULL "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Vattenfall')"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()

    # Rouvre exactement les grilles fermées par CETTE migration.
    horodatage = HORODATAGE_SQLITE if bind.dialect.name == "sqlite" else HORODATAGE_POSTGRES
    bind.execute(
        sa.text(
            "UPDATE energy_offers SET valid_to = NULL, closure_reason = NULL "
            "WHERE closure_reason = 'withdrawn' "
            "AND valid_to = " + horodatage + " "
            "AND provider_id IN (SELECT id FROM energy_providers WHERE name = 'Vattenfall')"
        )
    )

    # Restaure les URLs d'origine (uniquement si la valeur actuelle est celle de
    # l'upgrade, pour ne pas écraser une personnalisation postérieure).
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '" + _json([ENERCOOP_ANCIEN]) + "' WHERE name = 'Enercoop'"
            " AND scraper_urls = '" + _json([ENERCOOP_NOUVEAU]) + "'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = REPLACE(scraper_urls, '"
            + OCTOPUS_NOUVEAU
            + "', '"
            + OCTOPUS_ANCIEN
            + "') WHERE name = 'Octopus'"
            " AND scraper_urls LIKE '%" + OCTOPUS_NOUVEAU + "%'"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE energy_providers SET scraper_urls = '"
            + _json(
                [
                    (
                        "https://www.vattenfall.fr/sites/default/files/documents/2025-11/"
                        "25_08-B2C-GT-Elec_Verte_Equilibre_1.pdf"
                    )
                ]
            )
            + "' WHERE name = 'Vattenfall' AND scraper_urls IS NULL"
        )
    )
