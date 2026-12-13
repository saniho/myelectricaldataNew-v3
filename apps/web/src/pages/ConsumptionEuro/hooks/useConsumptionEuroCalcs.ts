import { useMemo } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { isSinglePriceOption, isWeekendDay, isWeekendOffpeakOption, isWeekendPriceOption, offpeakRangesResolver, offpeakFraction } from '@/utils/offpeakHours'
import { tempoApi, type TempoDay } from '@/api/tempo'
import { zenFlexDaysQueryOptions } from '@/api/zen-flex'
import { ZEN_FLEX_OFFPEAK_RANGES, buildZenFlexCalendar, getZenFlexDayPrices, isZenFlexOffer, zenFlexClock, zenFlexDateKey, type ZenFlexDayType } from '@/utils/zenFlex'
import type { EnergyOffer } from '@/api/energy'
import type { YearlyCost, MonthlyCost, SelectedOfferWithProvider } from '../types/euro.types'
import type { APIResponse, EnedisMeasure, MeasureReading, PDL } from '@/types/api'
import { getIntervalLength, getReadings, getUnit, hasReadings, readingEnergyWh, readingHours } from '@/utils/enedisMeasure'

interface UseConsumptionEuroCalcsProps {
  selectedPDL: string | null
  selectedPDLDetails: PDL | undefined
  selectedOffer: SelectedOfferWithProvider | null
  hcHpCalculationTrigger: number
}

// Parse price that may be string (Decimal) or number
const parsePrice = (price: number | string | undefined | null): number => {
  if (price === undefined || price === null) return 0
  const numPrice = typeof price === 'string' ? parseFloat(price) : price
  return isNaN(numPrice) ? 0 : numPrice
}

// Get Tempo prices for a specific day color
const getTempoPrices = (offer: EnergyOffer, color: 'BLUE' | 'WHITE' | 'RED'): { hcPrice: number; hpPrice: number } => {
  switch (color) {
    case 'BLUE':
      return {
        hcPrice: parsePrice(offer.tempo_blue_hc),
        hpPrice: parsePrice(offer.tempo_blue_hp)
      }
    case 'WHITE':
      return {
        hcPrice: parsePrice(offer.tempo_white_hc),
        hpPrice: parsePrice(offer.tempo_white_hp)
      }
    case 'RED':
      return {
        hcPrice: parsePrice(offer.tempo_red_hc),
        hpPrice: parsePrice(offer.tempo_red_hp)
      }
  }
}

// Get the appropriate price based on offer type (for non-Tempo offers)
const getOfferPrices = (offer: EnergyOffer | null): { hcPrice: number; hpPrice: number; basePrice: number } => {
  if (!offer) return { hcPrice: 0, hpPrice: 0, basePrice: 0 }

  const offerType = offer.offer_type

  switch (offerType) {
    case 'BASE':
      return {
        hcPrice: parsePrice(offer.base_price),
        hpPrice: parsePrice(offer.base_price),
        basePrice: parsePrice(offer.base_price)
      }
    case 'HC_HP':
      return {
        hcPrice: parsePrice(offer.hc_price),
        hpPrice: parsePrice(offer.hp_price),
        basePrice: 0
      }
    case 'TEMPO':
      // Default to blue for fallback (when no tempo data available)
      return {
        hcPrice: parsePrice(offer.tempo_blue_hc),
        hpPrice: parsePrice(offer.tempo_blue_hp),
        basePrice: 0
      }
    case 'EJP':
      // Use normal price for most days
      return {
        hcPrice: parsePrice(offer.ejp_normal),
        hpPrice: parsePrice(offer.ejp_normal),
        basePrice: parsePrice(offer.ejp_normal)
      }
    case 'WEEKEND':
      // Use weekday prices as default
      return {
        hcPrice: parsePrice(offer.hc_price),
        hpPrice: parsePrice(offer.hp_price),
        basePrice: parsePrice(offer.base_price)
      }
    case 'SEASONAL':
      // Use winter prices as default (higher)
      return {
        hcPrice: parsePrice(offer.hc_price_winter) || parsePrice(offer.hc_price),
        hpPrice: parsePrice(offer.hp_price_winter) || parsePrice(offer.hp_price),
        basePrice: 0
      }
    default:
      return {
        hcPrice: parsePrice(offer.hc_price) || parsePrice(offer.base_price),
        hpPrice: parsePrice(offer.hp_price) || parsePrice(offer.base_price),
        basePrice: parsePrice(offer.base_price)
      }
  }
}

// Prix du samedi et du dimanche des offres Week-end (repli : prix de semaine s'il n'est pas renseigné),
// comme l'export Home Assistant. BASE_WEEKEND : prix unique, base_price_weekend toute la journée.
const getWeekendPrices = (offer: EnergyOffer, weekday: { hcPrice: number; hpPrice: number }): { hcPrice: number; hpPrice: number } => {
  if ((offer.offer_type || '').trim().toUpperCase() === 'BASE_WEEKEND') {
    const base = parsePrice(offer.base_price_weekend) || weekday.hpPrice
    return { hcPrice: base, hpPrice: base }
  }
  return {
    hcPrice: parsePrice(offer.hc_price_weekend) || weekday.hcPrice,
    hpPrice: parsePrice(offer.hp_price_weekend) || weekday.hpPrice,
  }
}

/** Relevé de consommation détaillé, dédoublonné et prêt pour le calcul des coûts */
export interface DetailReading {
  date: Date
  /** YYYY-MM-DD (UTC) — couleur Tempo */
  dateKey: string
  /** Jour civil de Paris — calendrier Zen Flex */
  zenFlexDay: string
  energyKwh: number
  /** Durée du relevé en minutes (partage HC/HP au prorata des minutes) */
  durationMin: number
  /** Heure du relevé en heure locale (plages HC du compteur) */
  localH: number
  localM: number
  /** Heure du relevé en heure de Paris (grille fixe Zen Flex) */
  zenH: number
  zenM: number
}

/**
 * Lit tous les lots de consommation détaillée du PDL depuis le cache et les
 * dédoublonne par instant. Indépendant de l'offre : le partage HC/HP et les prix
 * se calculent ensuite par offre (computeYearlyCosts).
 */
export function collectDetailReadings(queryClient: QueryClient, selectedPDL: string): DetailReading[] {
  const allDetailQueries = queryClient.getQueryCache().findAll({
    queryKey: ['consumptionDetail', selectedPDL],
    exact: false,
  })

  const collected: DetailReading[] = []

  allDetailQueries.forEach((query) => {
    const response = query.state.data as APIResponse<EnedisMeasure> | null
    const data = response?.data

    if (!hasReadings(data)) return

    const readings = getReadings(data)
    const unit = getUnit(data) || 'W'
    const intervalLength = getIntervalLength(data) || 'PT30M'

    readings.forEach((reading: MeasureReading) => {
      if (!reading.date || Number.isNaN(reading.value)) return

      const dateTimeStr = reading.date.includes('T')
        ? reading.date
        : reading.date.replace(' ', 'T')
      const apiDateTime = new Date(dateTimeStr)

      // Énergie du relevé, au pas qui lui est propre (MED-24)
      const energyWh = readingEnergyWh(reading, unit, intervalLength)

      // Les deux horloges : locale (plages du compteur) et Paris (grille Zen Flex)
      const { hour, minute } = zenFlexClock(reading.date)

      collected.push({
        date: apiDateTime,
        // Get date key for tempo lookup (YYYY-MM-DD)
        dateKey: apiDateTime.toISOString().split('T')[0],
        zenFlexDay: zenFlexDateKey(reading.date),
        energyKwh: energyWh / 1000,
        durationMin: readingHours(reading, intervalLength) * 60,
        localH: apiDateTime.getHours(),
        localM: apiDateTime.getMinutes(),
        zenH: hour,
        zenM: minute,
      })
    })
  })

  if (collected.length === 0) return []

  // Remove duplicates
  const uniqueReadingsMap = new Map<string, DetailReading>()
  collected.forEach(reading => {
    uniqueReadingsMap.set(reading.date.toISOString(), reading)
  })
  return Array.from(uniqueReadingsMap.values())
}

/** Données calendaires nécessaires au calcul des coûts d'une offre */
export interface YearlyCostContext {
  /** Plages HC du compteur du PDL (format tableau ou objet hérité) */
  offpeakHours?: PDL['offpeak_hours'] | null
  /** Couleur Tempo par jour (RTE) : vide tant que les jours ne sont pas chargés */
  tempoColorMap: Map<string, 'BLUE' | 'WHITE' | 'RED'>
  /** Type de jour Zen Flex (EDF) par jour civil */
  zenFlexCalendar: Map<string, ZenFlexDayType>
}

/**
 * Coûts par période glissante de 365 jours, recalculés avec la grille de `offer`
 * sur les mêmes relevés : c'est le cœur de la comparaison d'offres (prix différents,
 * consommation réelle identique).
 */
export function computeYearlyCosts(
  readings: DetailReading[],
  offer: SelectedOfferWithProvider | null | undefined,
  ctx: YearlyCostContext
): YearlyCost[] {
  if (readings.length === 0 || !offer) {
    return []
  }

  const isTempo = offer.offer_type === 'TEMPO'
  // Zen Flex : grille HC fixée par EDF (13h-18h, 20h-8h), pas celle du contrat Enedis
  // Tempo : heures creuses fixes, les plages saisonnières ne s'appliquent pas
  const isZenFlex = isZenFlexOffer(offer)
  const offpeakRangesAt = isZenFlex
    ? () => ZEN_FLEX_OFFPEAK_RANGES
    : offpeakRangesResolver(ctx.offpeakHours, { ignoreSeasons: isTempo })
  const defaultPrices = getOfferPrices(offer)
  // Offres Week-end : prix propre au samedi et au dimanche (add-on, issue #78)
  const weekendPricing = isWeekendPriceOption(offer.offer_type)
  const weekendPrices = weekendPricing ? getWeekendPrices(offer, defaultPrices) : null
  // Nuit & Week-end : samedi et dimanche entièrement en heures creuses
  const weekendOffpeak = isWeekendOffpeakOption(offer.offer_type)
  // Offre à prix unique (BASE, BASE_WEEKEND) : pas d'heures creuses, les plages du compteur ne comptent pas
  const singlePrice = isSinglePriceOption(offer.offer_type)
  const subscriptionMonthly = parsePrice(offer.subscription_price)

  // reduce et non Math.max(...) : six ans de courbe dépassent la limite d'arguments de Safari (MED-64)
  const mostRecentDate = readings.reduce((max, r) => r.date > max ? r.date : max, readings[0].date)

  // Define 2 rolling 365-day periods
  const periods = []

  // Period 1: Last 365 days, en jours calendaires entiers (MED-127) : le premier jour part de minuit,
  // sinon ses relevés d'avant l'heure du dernier relevé sortent des deux périodes alors que le jour
  // comptait comme couvert (abonnement et moyennes sur une journée entière)
  const period1End = new Date(mostRecentDate)
  const period1Start = new Date(mostRecentDate)
  period1Start.setHours(0, 0, 0, 0)
  period1Start.setDate(period1Start.getDate() - 364)

  periods.push({
    start: period1Start,
    end: period1End,
    label: period1End.getFullYear().toString()
  })

  // Period 2: Previous 365 days, jusqu'à la veille de period1Start incluse (fin de journée)
  const period2End = new Date(period1Start.getTime() - 1)
  const period2Start = new Date(period1Start)
  period2Start.setDate(period2Start.getDate() - 365)

  periods.push({
    start: period2Start,
    end: period2End,
    label: period2End.getFullYear().toString()
  })

  const result = periods.map(period => {
    const periodReadings = readings.filter(r => r.date >= period.start && r.date <= period.end)
    // Jours avec relevés absents du calendrier Zen Flex : facturés au prix Éco, comptés pour l'affichage
    const zenFlexUnknownDays = new Set<string>()

    // Group by month
    const monthlyData: Record<string, {
      hcKwh: number
      hpKwh: number
      hcCost: number
      hpCost: number
      daysWithData: Set<string>
      // For tempo statistics
      blueKwh: number
      whiteKwh: number
      redKwh: number
      unknownKwh: number
    }> = {}

    periodReadings.forEach(reading => {
      const monthKey = `${reading.date.getFullYear()}-${String(reading.date.getMonth() + 1).padStart(2, '0')}`
      const dayKey = reading.date.toDateString()

      if (!monthlyData[monthKey]) {
        monthlyData[monthKey] = {
          hcKwh: 0,
          hpKwh: 0,
          hcCost: 0,
          hpCost: 0,
          daysWithData: new Set(),
          blueKwh: 0,
          whiteKwh: 0,
          redKwh: 0,
          unknownKwh: 0
        }
      }

      // Part en heures creuses : au prorata des minutes du relevé, selon la grille de l'offre
      const hcShare = singlePrice
        ? 0
        : weekendOffpeak && isWeekendDay(reading.date)
          ? 1
          : offpeakFraction(
              isZenFlex ? reading.zenH : reading.localH,
              isZenFlex ? reading.zenM : reading.localM,
              reading.durationMin,
              offpeakRangesAt(reading.date)
            )

      // Get the price for this reading
      let hcPrice = defaultPrices.hcPrice
      let hpPrice = defaultPrices.hpPrice

      if (weekendPrices && isWeekendDay(reading.date)) {
        hcPrice = weekendPrices.hcPrice
        hpPrice = weekendPrices.hpPrice
      }

      if (isTempo) {
        const tempoColor = ctx.tempoColorMap.get(reading.dateKey)
        if (tempoColor) {
          const tempoPrices = getTempoPrices(offer, tempoColor)
          hcPrice = tempoPrices.hcPrice
          hpPrice = tempoPrices.hpPrice

          // Track kWh by tempo color
          if (tempoColor === 'BLUE') {
            monthlyData[monthKey].blueKwh += reading.energyKwh
          } else if (tempoColor === 'WHITE') {
            monthlyData[monthKey].whiteKwh += reading.energyKwh
          } else if (tempoColor === 'RED') {
            monthlyData[monthKey].redKwh += reading.energyKwh
          }
        } else {
          // No tempo data for this day, use blue as default
          monthlyData[monthKey].unknownKwh += reading.energyKwh
        }
      }

      if (isZenFlex && reading.zenFlexDay) {
        // Jour Sobriété au prix Sobriété, Éco et Bonus au prix Éco, jour inconnu au prix Éco
        const zenFlexPrices = getZenFlexDayPrices(offer, ctx.zenFlexCalendar.get(reading.zenFlexDay))
        hcPrice = zenFlexPrices.hcPrice
        hpPrice = zenFlexPrices.hpPrice
        if (!zenFlexPrices.known) zenFlexUnknownDays.add(reading.zenFlexDay)
      }

      const hcKwh = reading.energyKwh * hcShare
      const hpKwh = reading.energyKwh - hcKwh
      monthlyData[monthKey].hcKwh += hcKwh
      monthlyData[monthKey].hcCost += hcKwh * hcPrice
      monthlyData[monthKey].hpKwh += hpKwh
      monthlyData[monthKey].hpCost += hpKwh * hpPrice
      monthlyData[monthKey].daysWithData.add(dayKey)
    })

    // Calculate costs for each month (including partial months)
    const months: MonthlyCost[] = Object.keys(monthlyData).sort().map(monthKey => {
      const data = monthlyData[monthKey]
      const totalKwh = data.hcKwh + data.hpKwh

      // Tempo et Zen Flex : coûts calculés relevé par relevé (prix du jour)
      // Autres types : calculés ici
      const pricedPerReading = isTempo || isZenFlex || weekendPricing
      const hcCost = pricedPerReading ? data.hcCost : data.hcKwh * defaultPrices.hcPrice
      const hpCost = pricedPerReading ? data.hpCost : data.hpKwh * defaultPrices.hpPrice
      const consumptionCost = hcCost + hpCost

      // Subscription cost for the month (prorated for partial months)
      const daysInMonth = new Date(parseInt(monthKey.split('-')[0]), parseInt(monthKey.split('-')[1]), 0).getDate()
      const subscriptionCost = (data.daysWithData.size / daysInMonth) * subscriptionMonthly

      return {
        month: monthKey,
        monthLabel: new Date(monthKey + '-01').toLocaleDateString('fr-FR', { month: 'short', year: 'numeric' }),
        totalKwh,
        hcKwh: data.hcKwh,
        hpKwh: data.hpKwh,
        consumptionCost,
        subscriptionCost,
        totalCost: consumptionCost + subscriptionCost,
        hcCost,
        hpCost,
        daysWithData: data.daysWithData.size
      }
    })

    // Calculate totals
    const totalKwh = months.reduce((sum, m) => sum + m.totalKwh, 0)
    const hcKwh = months.reduce((sum, m) => sum + m.hcKwh, 0)
    const hpKwh = months.reduce((sum, m) => sum + m.hpKwh, 0)
    const consumptionCost = months.reduce((sum, m) => sum + m.consumptionCost, 0)
    const subscriptionCost = months.reduce((sum, m) => sum + m.subscriptionCost, 0)
    const hcCost = months.reduce((sum, m) => sum + m.hcCost, 0)
    const hpCost = months.reduce((sum, m) => sum + m.hpCost, 0)
    const totalCost = consumptionCost + subscriptionCost
    // Moyennes sur les jours couverts : une période du 14 nov. au 13 nov. touche 13 mois du calendrier
    // (deux mois partiels) mais ne compte que 12 mois de données
    const days = months.reduce((sum, m) => sum + m.daysWithData, 0)
    const MONTH_DAYS = 365.25 / 12

    return {
      year: period.label,
      periodLabel: `${period.start.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })} - ${period.end.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })}`,
      months,
      totalKwh,
      hcKwh,
      hpKwh,
      totalCost,
      consumptionCost,
      subscriptionCost,
      hcCost,
      hpCost,
      days,
      avgDailyCost: days > 0 ? totalCost / days : 0,
      avgMonthlyCost: days > 0 ? (totalCost / days) * MONTH_DAYS : 0,
      avgMonthlyKwh: days > 0 ? (totalKwh / days) * MONTH_DAYS : 0,
      ...(isZenFlex ? { zenFlexUnknownDays: zenFlexUnknownDays.size } : {})
    }
  }).filter(p => p.months.length >= 1) // Include periods with at least 1 month of data

  return result
}

export function useConsumptionEuroCalcs({
  selectedPDL,
  selectedPDLDetails,
  selectedOffer,
  hcHpCalculationTrigger: _hcHpCalculationTrigger
}: UseConsumptionEuroCalcsProps) {
  const queryClient = useQueryClient()

  // Determine date range for Tempo data (last 2 years)
  const tempoDateRange = useMemo(() => {
    const endDate = new Date()
    const startDate = new Date()
    startDate.setFullYear(startDate.getFullYear() - 2)
    return {
      startDate: startDate.toISOString().split('T')[0],
      endDate: endDate.toISOString().split('T')[0]
    }
  }, [])

  // Fetch Tempo days if offer is TEMPO type
  const { data: tempoResponse } = useQuery({
    queryKey: ['tempo-days', tempoDateRange.startDate, tempoDateRange.endDate],
    queryFn: () => tempoApi.getDays(tempoDateRange.startDate, tempoDateRange.endDate),
    enabled: selectedOffer?.offer_type === 'TEMPO',
    staleTime: 24 * 60 * 60 * 1000, // 24 hours - tempo data doesn't change for past days
  })

  // Calendrier Zen Flex (MED-33) : offre typée ZEN_FLEX ou nommée « Option Flex » (les offres de prod sont SEASONAL)
  const isZenFlex = isZenFlexOffer(selectedOffer)
  // Calendrier entier (lancement de l'offre le 01/11/2023 à demain, défauts de l'API) et non les deux dernières
  // années : les périodes calculées s'arrêtent au dernier relevé, qui peut être plus ancien qu'aujourd'hui
  const { data: zenFlexResponse } = useQuery({
    ...zenFlexDaysQueryOptions(),
    enabled: isZenFlex,
  })
  const zenFlexCalendar = useMemo(
    () => buildZenFlexCalendar(zenFlexResponse?.success && Array.isArray(zenFlexResponse.data) ? zenFlexResponse.data : []),
    [zenFlexResponse]
  )

  // Create a map of date -> tempo color for quick lookup
  const tempoColorMap = useMemo(() => {
    const map = new Map<string, 'BLUE' | 'WHITE' | 'RED'>()
    if (tempoResponse?.success && Array.isArray(tempoResponse.data)) {
      (tempoResponse.data as TempoDay[]).forEach(day => {
        map.set(day.date, day.color)
      })
    }
    return map
  }, [tempoResponse])

  // Calculate costs from detailed consumption data (relevés lus une fois, prix de l'offre appliqués)
  const yearlyCosts = useMemo(() => {
    if (!selectedPDL || !selectedOffer) {
      return []
    }
    return computeYearlyCosts(
      collectDetailReadings(queryClient, selectedPDL),
      selectedOffer,
      {
        offpeakHours: selectedPDLDetails?.offpeak_hours,
        tempoColorMap,
        zenFlexCalendar,
      }
    )
  }, [selectedPDL, selectedPDLDetails?.offpeak_hours, selectedOffer, queryClient, tempoColorMap, zenFlexCalendar])

  return {
    yearlyCosts
  }
}
