import type { ReactNode } from 'react'
import { describe, it, expect } from 'vitest'
import { renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { EnergyOffer } from '@/api/energy'
import type { APIResponse, EnedisMeasure, PDL } from '@/types/api'
import { buildMeasure } from '@/utils/enedisMeasure'
import { isSinglePriceOption, isWeekendOffpeakOption, isWeekendPriceOption } from '@/utils/offpeakHours'
import { useConsumptionEuroCalcs } from '../useConsumptionEuroCalcs'

// Add-on, issue #78 : EDF Zen Week-End Plus (type BASE_WEEKEND) comptait le prix de semaine
// tous les jours, et ses heures creuses venaient des plages du compteur alors que l'offre n'en a pas.

const PDL_ID = '12345678901234'
const KWH = 10 // par relevé
const WEEKDAY = 0.2
const WEEKEND = 0.15

// Semaine du lundi 2 au dimanche 8 novembre 2026 : un relevé à 3 h (en heures creuses) et un à 12 h par jour
const DAYS = ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05', '2026-11-06', '2026-11-07', '2026-11-08']
const READINGS = DAYS.flatMap((day) => [
  { date: `${day}T03:00:00`, value: KWH * 1000 },
  { date: `${day}T12:00:00`, value: KWH * 1000 },
])

const PDL_DETAILS = { usage_point_id: PDL_ID, offpeak_hours: ['22:00-06:00'] } as unknown as PDL

const offer = (fields: Partial<EnergyOffer>): EnergyOffer => ({
  id: 'offre-test',
  provider_id: 'test',
  name: 'Offre test',
  offer_type: 'BASE',
  subscription_price: 0,
  power_kva: 12,
  is_active: true,
  ...fields,
})

function yearCost(selectedOffer: EnergyOffer) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const measure: EnedisMeasure = buildMeasure(READINGS, { grandeurMetier: 'CONS', unite: 'Wh' })
  const response: APIResponse<EnedisMeasure> = { success: true, data: measure, timestamp: '2026-11-09T12:00:00Z' }
  queryClient.setQueryData(['consumptionDetail', PDL_ID, 'lot-0'], response)
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const { result } = renderHook(
    () => useConsumptionEuroCalcs({ selectedPDL: PDL_ID, selectedPDLDetails: PDL_DETAILS, selectedOffer, hcHpCalculationTrigger: 0 }),
    { wrapper },
  )
  return result.current.yearlyCosts[0]
}

describe('options tarifaires week-end', () => {
  it('reconnaît les offres à prix unique, à prix week-end et à week-end creux', () => {
    expect(isSinglePriceOption('BASE')).toBe(true)
    expect(isSinglePriceOption('base_weekend')).toBe(true)
    expect(isSinglePriceOption('HC_WEEKEND')).toBe(false)
    expect(isSinglePriceOption(null)).toBe(false)
    expect(isWeekendPriceOption('BASE_WEEKEND')).toBe(true)
    expect(isWeekendPriceOption('WEEKEND')).toBe(true)
    expect(isWeekendPriceOption('HC_NUIT_WEEKEND')).toBe(false)
    expect(isWeekendOffpeakOption('HC_NUIT_WEEKEND')).toBe(true)
  })
})

describe('useConsumptionEuroCalcs : offres week-end (issue #78)', () => {
  it('BASE_WEEKEND : prix réduit le samedi et le dimanche, aucune heure creuse', () => {
    const year = yearCost(offer({ offer_type: 'BASE_WEEKEND', base_price: WEEKDAY, base_price_weekend: WEEKEND }))

    expect(year.totalKwh).toBeCloseTo(14 * KWH, 6)
    expect(year.hcKwh).toBe(0)
    expect(year.consumptionCost).toBeCloseTo(10 * KWH * WEEKDAY + 4 * KWH * WEEKEND, 6)
  })

  it('BASE_WEEKEND sans prix week-end : prix de semaine tous les jours', () => {
    const year = yearCost(offer({ offer_type: 'BASE_WEEKEND', base_price: WEEKDAY }))

    expect(year.consumptionCost).toBeCloseTo(14 * KWH * WEEKDAY, 6)
  })

  it('HC_WEEKEND : prix HC et HP du week-end le samedi et le dimanche', () => {
    const year = yearCost(offer({
      offer_type: 'HC_WEEKEND', hc_price: 0.18, hp_price: 0.24, hc_price_weekend: 0.12, hp_price_weekend: 0.16,
    }))

    expect(year.hcKwh).toBeCloseTo(7 * KWH, 6)
    expect(year.consumptionCost).toBeCloseTo(5 * KWH * (0.18 + 0.24) + 2 * KWH * (0.12 + 0.16), 6)
  })

  it('HC_NUIT_WEEKEND : samedi et dimanche entièrement en heures creuses', () => {
    const year = yearCost(offer({ offer_type: 'HC_NUIT_WEEKEND', hc_price: 0.18, hp_price: 0.24 }))

    expect(year.hcKwh).toBeCloseTo(5 * KWH + 4 * KWH, 6)
    expect(year.hpKwh).toBeCloseTo(5 * KWH, 6)
    expect(year.consumptionCost).toBeCloseTo(9 * KWH * 0.18 + 5 * KWH * 0.24, 6)
  })

  it('BASE inchangé : prix unique tous les jours', () => {
    const year = yearCost(offer({ offer_type: 'BASE', base_price: WEEKDAY }))

    expect(year.consumptionCost).toBeCloseTo(14 * KWH * WEEKDAY, 6)
  })
})
