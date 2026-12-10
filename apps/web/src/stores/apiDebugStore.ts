import { create } from 'zustand'
import { persist } from 'zustand/middleware'

/**
 * Réglages du mode test/debug des appels API (mode client).
 *
 * - useCacheDefault : valeur initiale du paramètre use_cache sur l'écran Test API
 *   (true = cache passerelle, false = données fraîches Enedis, quota réduit).
 *
 * Stocké dans localStorage : c'est une préférence d'affichage/debug, pas une
 * configuration serveur.
 */
interface ApiDebugState {
  useCacheDefault: boolean
  setUseCacheDefault: (value: boolean) => void
}

export const useApiDebugStore = create<ApiDebugState>()(
  persist(
    (set) => ({
      useCacheDefault: true,
      setUseCacheDefault: (value) => set({ useCacheDefault: value }),
    }),
    { name: 'api-debug-storage' }
  )
)
