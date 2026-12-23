"""
Migration: Update LLUM scraper URLs — keep only the grille combine URL

The second URL (TRV fiche août 2024) does not publish a grille and made the scraper
report a partial read (site_read=False) on every pass. This migration keeps only the
official combine PDF, which publishes both sections (BASE CU4 and HEURES PLEINES /
HEURES CREUSES MU4).
"""
import asyncio
from sqlalchemy import text
from src.models.database import get_db


async def migrate():
    """Update LLUM scraper_urls to the single combine URL."""
    async for db in get_db():
        try:
            result = await db.execute(text("""
                UPDATE energy_providers
                SET scraper_urls = '["https://www.llum.fr/hubfs/grille-tarifaire-particulier_LLUM_-_PART_AOUT_2026_combine.pdf"]'::json
                WHERE name = 'LLUM energie';
            """))

            await db.commit()
            print("✅ Migration completed successfully")
            print("   - Updated LLUM energie scraper_urls to the single combine URL")
            print(f"   - Rows affected: {result.rowcount}")

        except Exception as e:
            await db.rollback()
            print(f"❌ Migration failed: {e}")
            raise
        finally:
            break


if __name__ == "__main__":
    asyncio.run(migrate())
