from .base import BasePriceScraper
from .edf_scraper import EDFPriceScraper
from .enercoop_scraper import EnercoopPriceScraper
from .totalenergies_scraper import TotalEnergiesPriceScraper
from .primeo_scraper import PrimeoEnergiePriceScraper
from .engie_scraper import EngieScraper
from .alpiq_scraper import AlpiqScraper
from .alterna_scraper import AlternaScraper
from .ekwateur_scraper import EkwateurScraper
from .octopus_scraper import OctopusScraper
from .mint_scraper import MintEnergieScraper
from .ohm_scraper import OHMPriceScraper
from .llum_scraper import LLUMPriceScraper
from .happe_scraper import HappEPriceScraper
from .gdb_scraper import GazDeBordeauxPriceScraper
from .plenitude_scraper import PlenitudePriceScraper
from .urbansolar_scraper import UrbanSolarPriceScraper

__all__ = [
    "BasePriceScraper",
    "EDFPriceScraper",
    "EnercoopPriceScraper",
    "TotalEnergiesPriceScraper",
    "PrimeoEnergiePriceScraper",
    "EngieScraper",
    "AlpiqScraper",
    "AlternaScraper",
    "EkwateurScraper",
    "OctopusScraper",
    "MintEnergieScraper",
    "OHMPriceScraper",
    "LLUMPriceScraper",
    "HappEPriceScraper",
    "GazDeBordeauxPriceScraper",
    "PlenitudePriceScraper",
    "UrbanSolarPriceScraper",
]

# Provider name to scraper class mapping
SCRAPERS = {
    "EDF": EDFPriceScraper,
    "Enercoop": EnercoopPriceScraper,
    "TotalEnergies": TotalEnergiesPriceScraper,
    "Priméo Énergie": PrimeoEnergiePriceScraper,
    "Engie": EngieScraper,
    "ALPIQ": AlpiqScraper,
    "Alterna": AlternaScraper,
    "Ekwateur": EkwateurScraper,
    "Octopus": OctopusScraper,
    # Vattenfall absent volontairement (MED-166) : la marque a cessé de vendre en
    # France le 01/07/2026 (cession à Alterna énergie, `vattenfall.fr` redirige
    # intégralement vers `alterna-energie.fr`, plus aucune grille publiée). Son
    # scraper a été supprimé et ses 18 grilles fermées en `withdrawn` par la
    # migration `20261221_1100_...` : le rafraîchissement ne doit pas les rouvrir.
    "Mint Énergie": MintEnergieScraper,
    # New providers added in Phase 4 Étape B
    "OHM": OHMPriceScraper,
    "LLUM energie": LLUMPriceScraper,
    "Happ-e": HappEPriceScraper,
    "Gaz de Bordeaux": GazDeBordeauxPriceScraper,
    "Plenitude": PlenitudePriceScraper,
    "Urban Solar": UrbanSolarPriceScraper,
}

# Default provider info (website URLs)
PROVIDER_DEFAULTS = {
    "EDF": {"website": "https://particulier.edf.fr"},
    "Enercoop": {"website": "https://www.enercoop.fr"},
    "TotalEnergies": {"website": "https://totalenergies.fr"},
    "Priméo Énergie": {"website": "https://www.primeo-energie.fr"},
    "Engie": {"website": "https://particuliers.engie.fr"},
    "ALPIQ": {"website": "https://particuliers.alpiq.fr"},
    "Alterna": {"website": "https://www.alterna-energie.fr"},
    "Ekwateur": {"website": "https://ekwateur.fr"},
    "Octopus": {"website": "https://octopusenergy.fr"},
    "Vattenfall": {"website": "https://www.vattenfall.fr"},
    "Mint Énergie": {"website": "https://www.mint-energie.com"},
    # New providers defaults
    "OHM": {"website": "https://ohm-energie.com"},
    "LLUM energie": {"website": "https://www.llum.fr"},
    "Happ-e": {"website": "https://happ-e.fr"},
    "Gaz de Bordeaux": {"website": "https://gazdebordeaux.fr"},
    "Plenitude": {"website": "https://www.eniplenitude.fr"},
    "Urban Solar": {"website": "https://urbansolarenergy.fr"},
}
