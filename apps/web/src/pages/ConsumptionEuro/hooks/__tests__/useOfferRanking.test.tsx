import type { ReactNode } from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { EnergyOffer } from '@/api/energy'
import type { APIResponse, EnedisMeasure, PDL as PDLDetails } from '@/types/api'
import { buildMeasure } from '@/utils/enedisMeasure'
import { tempoApi } from '@/api/tempo'
import { useOfferRanking } from '../useOfferRanking'

// Le hook Tempo n'est appelé que si une offre du classement est TEMPO
vi.mock('@/api/tempo', () => ({ tempoApi: { getDays: vi.fn() } }))

const PDL = '12345678901234'
const KWH_PER_DAY = 10
const PRICE_CHER = 0.25
const PRICE_MOYEN = 0.2
const PRICE_CHEAP = 0.15

const offer = (id: string, basePrice: number, extra: Partial<EnergyOffer> = {}): EnergyOffer => ({
  id,
  provider_id: 'p1',
  name: `Offre ${id}`,
  offer_type: 'BASE',
  subscription_price: 12,
  base_price: basePrice,
  power_kva: 9,
  is_active: true,
  ...extra,
})

const PROVIDERS = [{ id: 'p1', name: 'Fournisseur Test' }]

const days = (from: string, count: number): string[] => {
  const [year, month, day] = from.split('-').map(Number)
  return Array.from({ length: count }, (_, i) => new Date(Date.UTC(year, month - 1, day + i)).toISOString().slice(0, 10))
}

function setup(options: {
  offers: EnergyOffer[]
  enabled?: boolean
  withReadings?: boolean
  pdlDetails?: PDLDetails
}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  if (options.withReadings !== false) {
    const isoDays = days('2025-11-14', 365)
    const measure: EnedisMeasure = buildMeasure(
      isoDays.map((d) => ({ date: `${d}T12:00:00`, value: KWH_PER_DAY * 1000 })),
      { grandeurMetier: 'CONS', unite: 'Wh' }
    )
    const response: APIResponse<EnedisMeasure> = { success: true, data: measure, timestamp: '2026-11-28T12:00:00Z' }
    queryClient.setQueryData(['consumptionDetail', PDL, 'lot-0'], response)
  }
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  return renderHook(
    () =>
      useOfferRanking({
        offers: options.offers,
        providers: PROVIDERS,
        selectedPDL: PDL,
        selectedPDLDetails: options.pdlDetails,
        enabled: options.enabled ?? true,
      }),
    { wrapper }
  )
}

describe('useOfferRanking : classement des offres sur les relevés réels', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('trie par coût croissant et calcule l’écart vs la meilleure offre', () => {
    const { result } = setup({
      offers: [offer('cher', PRICE_CHER), offer('moyen', PRICE_MOYEN), offer('cheap', PRICE_CHEAP)],
    })

    const rows = result.current.ranking
    expect(rows.map((r) => r.offer.id)).toEqual(['cheap', 'moyen', 'cher'])
    expect(rows.map((r) => r.rank)).toEqual([1, 2, 3])
    expect(rows[0].delta).toBe(0)
    expect(rows[0].providerName).toBe('Fournisseur Test')

    // Même abonnement des trois côtés : l'écart = différence de prix × 3650 kWh
    // (0.20 − 0.15) × 3650 = 182.50 € et (0.25 − 0.15) × 3650 = 365 €
    expect(rows[1].delta).toBeCloseTo((PRICE_MOYEN - PRICE_CHEAP) * 3650, 5)
    expect(rows[2].delta).toBeCloseTo((PRICE_CHER - PRICE_CHEAP) * 3650, 5)
    expect(rows[0].periodLabel).toContain('2025')
  })

  it('hors comparaison (enabled=false) : aucun calcul', () => {
    const { result } = setup({ offers: [offer('a', PRICE_CHEAP)], enabled: false })

    expect(result.current.ranking).toEqual([])
    expect(result.current.isComputing).toBe(false)
  })

  it('sans relevés en cache : classement vide', () => {
    const { result } = setup({ offers: [offer('a', PRICE_CHEAP)], withReadings: false })

    expect(result.current.ranking).toEqual([])
    expect(result.current.isComputing).toBe(false)
  })

  it('offre TEMPO : attend le calendrier RTE puis classe avec les prix du jour', async () => {
    vi.mocked(tempoApi.getDays).mockResolvedValue({
      success: true,
      data: days('2025-11-14', 365).map((date) => ({ date, color: 'BLUE' })),
      timestamp: '2026-11-28T12:00:00Z',
    } as never)

    const { result } = setup({
      offers: [
        offer('base', PRICE_CHEAP),
        offer('tempo', 0, { offer_type: 'TEMPO', base_price: undefined, tempo_blue_hp: 0.1 }),
      ],
    })

    // Tant que le calendrier n'est pas servi, pas de classement (sinon prix par défaut)
    expect(result.current.ranking).toEqual([])
    expect(result.current.isComputing).toBe(true)

    await waitFor(() => expect(result.current.ranking).toHaveLength(2))

    // Jour entier en HP (relevés de midi) au prix bleu 0.10 < offre base 0.15
    expect(result.current.ranking[0].offer.id).toBe('tempo')
    expect(result.current.isComputing).toBe(false)
    expect(tempoApi.getDays).toHaveBeenCalled()
  })
})
