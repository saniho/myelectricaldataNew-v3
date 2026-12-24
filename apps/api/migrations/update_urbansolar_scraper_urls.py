"""
Migration: Urban Solar — retirer le PDF professionnel du périmètre

Les grilles « particuliers » d'Urban Solar publient HT et TTC : le scraper prend
le TTC (convention du projet). Le PDF professionnel (`TARIFS-SMB-PROFESSIONNELS-
HP-HC-AOUT.pdf`) ne publie que du HT (abonnement 6,50 € + part fixe d'acheminement
séparée) : lu comme une grille particulières, il aurait produit des prix faux.

Cette migration retire son URL de `scraper_urls` — le scraper ne lit donc plus
que les trois grilles particulières (SMB, BV Base, BV HP/HC), toutes datées
« Au 01/08/2026 ».

Écrit en SQLAlchemy pur (select/update ORM) : compatible PostgreSQL et SQLite,
contrairement au cast `::json` des migrations LLUM/Engie.

- `migrate()`   : retire l'URL pro si elle est encore en base (une personnalisation
                  admin sur les autres URLs n'est pas écrasée).
- `downgrade()` : remet l'URL pro à sa position d'origine (2e position).
"""
import asyncio
from sqlalchemy import select
from src.models.database import get_db
from src.models import EnergyProvider

PRO_URL = (
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-SMB-PROFESSIONNELS-HP-HC-AOUT.pdf"
)
# Position d'origine dans `scraper_urls` (ordre du site).
ORIGIN_ORDER = [
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-SMB-PARTICULIERS-AOUT-2026.pdf",
    PRO_URL,
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-BV-PARTICULIER-BASE.pdf",
    "https://www.urbansolarenergy.fr/wp-content/uploads/2026/08/"
    "TARIFS-BV-PARTICULIER-HPHC.pdf",
]


async def _provider(db) -> EnergyProvider | None:
    result = await db.execute(
        select(EnergyProvider).where(EnergyProvider.name == "Urban Solar")
    )
    return result.scalar_one_or_none()


async def migrate():
    """Retire l'URL pro des scraper_urls d'Urban Solar."""
    async for db in get_db():
        try:
            provider = await _provider(db)
            if not provider:
                print("ℹ️  Fournisseur Urban Solar absent : rien à migrer")
                return

            urls = list(provider.scraper_urls or [])
            if PRO_URL not in urls:
                print("ℹ️  URL pro déjà absente de scraper_urls : rien à migrer")
                return

            nouveaux = [u for u in urls if u != PRO_URL]
            provider.scraper_urls = nouveaux
            await db.commit()

            print("✅ Migration completed successfully")
            print("   - URL professionnelle retirée de scraper_urls (Urban Solar)")
            print(f"   - Avant : {len(urls)} URLs, après : {len(nouveaux)} URLs")
            for url in nouveaux:
                print(f"   - {url}")

        except Exception as e:
            await db.rollback()
            print(f"❌ Migration failed: {e}")
            raise
        finally:
            break


async def downgrade():
    """Remet l'URL pro à sa position d'origine (2e)."""
    async for db in get_db():
        try:
            provider = await _provider(db)
            if not provider:
                print("ℹ️  Fournisseur Urban Solar absent : rien à restaurer")
                return

            urls = list(provider.scraper_urls or [])
            if PRO_URL in urls:
                print("ℹ️  URL pro déjà présente : rien à restaurer")
                return

            # Reconstruction à l'ordre d'origine, en conservant les URLs connues.
            restaure = []
            connus = set(urls)
            for url in ORIGIN_ORDER:
                if url in connus or url == PRO_URL:
                    restaure.append(url)
                    connus.discard(url)
            restaure.extend(sorted(connus))  # URLs personnalisées inconnues
            provider.scraper_urls = restaure
            await db.commit()

            print("✅ Downgrade completed successfully")
            print("   - URL professionnelle restaurée (2e position)")
            for url in restaure:
                print(f"   - {url}")

        except Exception as e:
            await db.rollback()
            print(f"❌ Downgrade failed: {e}")
            raise
        finally:
            break


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "downgrade":
        asyncio.run(downgrade())
    else:
        asyncio.run(migrate())
