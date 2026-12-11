import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { exportApi } from '@/api/export'
import type { ExportConfig, HomeAssistantConfig } from '@/api/export'
import { pdlApi } from '@/api/pdl'
import HomeAssistant from '../HomeAssistant'

vi.mock('@/api/export', () => ({
  exportApi: {
    listConfigs: vi.fn(),
    getConfig: vi.fn(),
    updateConfig: vi.fn(),
    createConfig: vi.fn(),
    testConfig: vi.fn(),
    runExport: vi.fn(),
    runExportWithProgress: vi.fn(),
    importHAStatistics: vi.fn(),
    importHAStatisticsWithProgress: vi.fn(),
    clearHAStatistics: vi.fn(),
    listHAStatistics: vi.fn(),
    reinject: vi.fn(),
    readMetrics: vi.fn(),
  },
}))
vi.mock('@/api/pdl', () => ({ pdlApi: { list: vi.fn() } }))
vi.mock('@/stores/notificationStore', () => ({ toast: { success: vi.fn(), error: vi.fn() } }))

const haConfig: HomeAssistantConfig = {
  mqtt_broker: 'mqtt.example.com',
  mqtt_port: 1883,
  entity_prefix: 'myelectricaldata',
  discovery_prefix: 'homeassistant',
}
const config: ExportConfig = {
  id: 'ha-1', name: 'Home Assistant', export_type: 'home_assistant', config: haConfig,
  is_enabled: true, export_consumption: true, export_production: true,
  export_detailed: false, export_interval_minutes: 30, export_count: 5,
}

const TIMESTAMP = '2026-12-04T00:00:00Z'
const ok = <T,>(data: T) => ({ success: true as const, data, timestamp: TIMESTAMP })

const PDL = '09764109908394'
const pdl = { id: 'pdl-1', usage_point_id: PDL, name: 'Maison', created_at: TIMESTAMP, is_active: true }

function afficherPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><HomeAssistant /></QueryClientProvider>)
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(exportApi.listConfigs).mockResolvedValue(ok({ configs: [config], count: 1 }))
  vi.mocked(exportApi.getConfig).mockResolvedValue(ok(config))
  vi.mocked(exportApi.readMetrics).mockResolvedValue(
    ok({ success: true, message: 'Lu 0 message(s)', metrics: [], errors: [] })
  )
  vi.mocked(exportApi.reinject).mockResolvedValue(
    ok({ success: true, message: '3 valeur(s) réinjectée(s)', published: 3 })
  )
  vi.mocked(pdlApi.list).mockResolvedValue(ok([pdl]))
})

describe('Réinjection de valeurs', () => {
  it('publie la période choisie sans déclencher d’export planifié', async () => {
    afficherPage()

    const bouton = await screen.findByRole('button', { name: 'Réinjecter' })
    await waitFor(() => expect(bouton).toBeEnabled())

    fireEvent.change(screen.getByLabelText('Point de livraison'), { target: { value: PDL } })
    fireEvent.change(screen.getByLabelText('Type de valeurs'), { target: { value: 'production' } })
    fireEvent.change(screen.getByLabelText('Granularité'), { target: { value: 'detailed' } })
    fireEvent.change(screen.getByLabelText('Du'), { target: { value: '2026-12-01' } })
    fireEvent.change(screen.getByLabelText('Au'), { target: { value: '2026-12-03' } })
    fireEvent.click(bouton)

    await waitFor(() => expect(exportApi.reinject).toHaveBeenCalledTimes(1))
    const [id, corps] = vi.mocked(exportApi.reinject).mock.calls[0]
    expect(id).toBe(config.id)
    expect(corps).toEqual({
      usage_point_id: PDL,
      data_type: 'production',
      granularity: 'detailed',
      start_date: '2026-12-01',
      end_date: '2026-12-03',
    })
    // Aucun export planifié ni import Energy Dashboard lancé par la réinjection
    expect(exportApi.runExportWithProgress).not.toHaveBeenCalled()
    expect(exportApi.runExport).not.toHaveBeenCalled()
    expect(exportApi.importHAStatisticsWithProgress).not.toHaveBeenCalled()
  })

  it('refuse une période inversée avant tout appel API', async () => {
    afficherPage()

    const bouton = await screen.findByRole('button', { name: 'Réinjecter' })
    await waitFor(() => expect(bouton).toBeEnabled())

    fireEvent.change(screen.getByLabelText('Du'), { target: { value: '2026-12-03' } })
    fireEvent.change(screen.getByLabelText('Au'), { target: { value: '2026-12-01' } })
    fireEvent.click(bouton)

    expect(exportApi.reinject).not.toHaveBeenCalled()
  })

  it('affiche les granularités en français sans chaîne technique dans le DOM', async () => {
    afficherPage()

    const granularite = await screen.findByLabelText('Granularité')
    const options = Array.from(granularite.querySelectorAll('option')).map((o) => o.textContent)
    expect(options).toEqual([
      'Quotidien (1 point par jour)',
      'Détaillé (points de 30 minutes)',
    ])

    const corps = document.body.textContent || ''
    for (const brut of ['consumption/daily', 'consumption/detailed', 'production/daily']) {
      expect(corps).not.toContain(brut)
    }
  })
})
