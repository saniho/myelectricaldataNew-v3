import { useMemo } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { tempoApi, type TempoDay } from '@/api/tempo'
import { zenFlexDaysQueryOptions } from '@/api/zen-flex'
import type { EnergyOffer } from '@/api/energy'
import type { PDL } from '@/types/api'
import { buildZenFlexCalendar, isZenFlexOffer } from '@/utils/zenFlex'
import { collectDetailReadings, computeYearlyCosts } from './useConsumptionEuroCalcs'

export interface OfferRankingRow {
  offer: EnergyOffer
  providerName: string
  /** Coût sur la période la plus récente (365 jours glissants), consommation réelle */
  totalCost: number
  periodLabel: string
  /** Écart vs la meilleure offre (0 pour la meilleure) */
  delta: number
  rank: number
}

interface UseOfferRankingParams {
  /** Offres à classer (liste de compatibilité du sélecteur de comparaison) */
  offers: EnergyOffer[]
  providers: Array<{ id: string; name: string }>
  selectedPDL: string | null
  selectedPDLDetails: PDL | undefined
  /** Le classement n'est calculé que pendant une comparaison (coût CPU : N offres × relevés) */
  enabled: boolean
}

/**
 * Classement de toutes les offres compatibles : chaque grille est appliquée aux
 * mêmes relevés du PDL (computeYearlyCosts), les offres sont triées par coût
 * croissant sur la période la plus récente.
 *
 * Tempo et Zen Flex ont besoin de leurs calendriers : le classement attend que
 * les requêtes soient servies avant de calculer, sinon ces offres seraient
 * classées avec des prix par défaut.
 */
export function useOfferRanking({
  offers,
  providers,
  selectedPDL,
  selectedPDLDetails,
  enabled,
}: UseOfferRankingParams) {
  const queryClient = useQueryClient()
  const needsTempo = enabled && offers.some((o) => o.offer_type === 'TEMPO')
  const needsZen = enabled && offers.some((o) => isZenFlexOffer(o))

  // Même clé de cache que useConsumptionEuroCalcs : un seul appel Tempo pour toute la page
  const tempoDateRange = useMemo(() => {
    const endDate = new Date()
    const startDate = new Date()
    startDate.setFullYear(startDate.getFullYear() - 2)
    return {
      startDate: startDate.toISOString().split('T')[0],
      endDate: endDate.toISOString().split('T')[0],
    }
  }, [])

  const { data: tempoResponse, isFetched: tempoFetched } = useQuery({
    queryKey: ['tempo-days', tempoDateRange.startDate, tempoDateRange.endDate],
    queryFn: () => tempoApi.getDays(tempoDateRange.startDate, tempoDateRange.endDate),
    enabled: needsTempo,
    staleTime: 24 * 60 * 60 * 1000,
  })

  const { data: zenFlexResponse, isFetched: zenFetched } = useQuery({
    ...zenFlexDaysQueryOptions(),
    enabled: needsZen,
  })

  const tempoColorMap = useMemo(() => {
    const map = new Map<string, 'BLUE' | 'WHITE' | 'RED'>()
    if (tempoResponse?.success && Array.isArray(tempoResponse.data)) {
      (tempoResponse.data as TempoDay[]).forEach((day) => {
        map.set(day.date, day.color)
      })
    }
    return map
  }, [tempoResponse])

  const zenFlexCalendar = useMemo(
    () => buildZenFlexCalendar(zenFlexResponse?.success && Array.isArray(zenFlexResponse.data) ? zenFlexResponse.data : []),
    [zenFlexResponse]
  )

  const ranking = useMemo<OfferRankingRow[]>(() => {
    if (!enabled || !selectedPDL || offers.length === 0) return []
    if ((needsTempo && !tempoFetched) || (needsZen && !zenFetched)) return []

    const readings = collectDetailReadings(queryClient, selectedPDL)
    if (readings.length === 0) return []

    const rows = offers
      .map((offer) => {
        const costs = computeYearlyCosts(readings, offer, {
          offpeakHours: selectedPDLDetails?.offpeak_hours,
          tempoColorMap,
          zenFlexCalendar,
        })
        const period = costs[0]
        return period ? { offer, totalCost: period.totalCost, periodLabel: period.periodLabel } : null
      })
      .filter((row): row is { offer: EnergyOffer; totalCost: number; periodLabel: string } => row !== null)

    if (rows.length === 0) return []
    rows.sort((a, b) => a.totalCost - b.totalCost)
    const best = rows[0].totalCost

    return rows.map((row, index) => ({
      ...row,
      rank: index + 1,
      delta: row.totalCost - best,
      providerName: providers.find((p) => p.id === row.offer.provider_id)?.name ?? 'Fournisseur inconnu',
    }))
  }, [
    enabled,
    selectedPDL,
    offers,
    selectedPDLDetails?.offpeak_hours,
    queryClient,
    tempoColorMap,
    zenFlexCalendar,
    needsTempo,
    tempoFetched,
    needsZen,
    zenFetched,
    providers,
  ])

  // Calendriers en chargement (les offres concernées seraient mal classées)
  const isComputing =
    enabled &&
    offers.length > 0 &&
    ranking.length === 0 &&
    ((needsTempo && !tempoFetched) || (needsZen && !zenFetched))

  return { ranking, isComputing }
}
