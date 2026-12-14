import { queryOptions } from '@tanstack/react-query'
import { energyApi, type EnergyOffer, type EnergyProvider, type LocalOffersStatus, type OfferStats } from './energy'

/**
 * Offers including closed ones (inactive or valid_to in the past), needed to find a PDL's offer
 * even after its price grid has been closed (MED-67).
 *
 * Single definition of this cache entry: every reader of ['energy-offers', 'with-history'] must
 * go through it, so the cache always holds EnergyOffer[] whatever page filled it first.
 * Callers add their own staleTime / refetch options by spreading the result.
 */
export const offersWithHistoryQueryOptions = () =>
  queryOptions({
    queryKey: ['energy-offers', 'with-history'],
    queryFn: async (): Promise<EnergyOffer[]> => {
      const response = await energyApi.getOffers(undefined, true)
      return response.success && Array.isArray(response.data) ? response.data : []
    },
  })

/**
 * Active providers. Same single-definition rule as above: the cache under ['energy-providers']
 * always holds EnergyProvider[] (MED-67 review).
 */
export const providersQueryOptions = () =>
  queryOptions({
    queryKey: ['energy-providers'],
    queryFn: async (): Promise<EnergyProvider[]> => {
      const response = await energyApi.getProviders()
      return response.success && Array.isArray(response.data) ? response.data : []
    },
  })

/**
 * Catalogue : compteurs d'offres et de grilles fermées automatiquement (MED-165).
 * Single definition of ['energy-offers', 'stats'].
 */
export const offerStatsQueryOptions = () =>
  queryOptions({
    queryKey: ['energy-offers', 'stats'],
    queryFn: async (): Promise<OfferStats> => {
      const response = await energyApi.getOfferStats()
      return response.success && response.data
        ? response.data
        : { total: 0, active: 0, closed_auto: 0, closed_by_reason: {} }
    },
  })

/**
 * État du rafraîchissement local des offres (MED-165) : reinterrogé toutes les 3 s pendant un
 * passage de scraping, puis à chaque ouverture du catalogue. Hors mode local, le serveur répond
 * `enabled: false` et la page n'affiche pas le panneau.
 */
export const localOffersStatusQueryOptions = () =>
  queryOptions({
    queryKey: ['local-offers-status'],
    queryFn: async (): Promise<LocalOffersStatus> => {
      const response = await energyApi.getLocalOffersStatus()
      return response.success && response.data
        ? response.data
        : { enabled: false, refreshing: false, started_at: null, finished_at: null, providers: [], closed: null, error: null }
    },
    refetchInterval: (query) => (query.state.data?.refreshing ? 3000 : false),
    staleTime: 0,
  })
