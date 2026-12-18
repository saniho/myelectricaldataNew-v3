import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { apiClient } from '@/api/client'
import { energyApi, type LocalOffersStatus } from '@/api/energy'
import { pdlApi } from '@/api/pdl'
import { syncApi } from '@/api/sync'
import Sante from '../Sante'

// MED-165 : l'écran Santé doit dire si tout s'est bien passé (verdict global +
// carte du dernier rafraîchissement local des offres).
vi.mock('@/api/client', () => ({ apiClient: { get: vi.fn() } }))
vi.mock('@/api/pdl', () => ({ pdlApi: { list: vi.fn() } }))
vi.mock('@/api/sync', () => ({ syncApi: { getStatus: vi.fn() } }))
vi.mock('@/api/energy', () => ({ energyApi: { getLocalOffersStatus: vi.fn() } }))

const TS = '2026-12-14T09:00:00Z'

const SYNCHRO_OK = {
  pdls: [
    {
      usage_point_id: '70000000000001',
      sync_types: {
        consumption_daily: {
          status: 'success', last_sync_at: TS, next_sync_at: TS,
          oldest_data_date: null, newest_data_date: null, total_records: 10, error_message: null,
        },
      },
    },
  ],
  count: 1,
  next_scheduled_sync_at: '2026-12-14T18:00:00Z',
  last_scheduled_sync: { started_at: TS, finished_at: TS, success: true, error: null },
}

const OFFRES_OK: LocalOffersStatus = {
  enabled: true,
  refreshing: false,
  started_at: '2026-12-14T05:15:00Z',
  finished_at: '2026-12-14T05:19:00Z',
  providers: [
    { name: 'EDF', success: true, offers_created: 1, offers_updated: 48, offers_closed: 0, error: null },
    { name: 'Enercoop', success: true, offers_created: 0, offers_updated: 33, offers_closed: 0, error: null },
  ],
  closed: { superseded: 2, period: 0 },
  error: null,
}

const OFFRES_DESACTIVEES: LocalOffersStatus = {
  enabled: false, refreshing: false, started_at: null, finished_at: null,
  providers: [], closed: null, error: null,
}

let offresLocales: LocalOffersStatus = OFFRES_OK
let pingEnPanne = false

const verdict = () => within(screen.getByRole('status'))

beforeEach(() => {
  offresLocales = OFFRES_OK
  pingEnPanne = false
  vi.clearAllMocks()
  vi.mocked(apiClient.get).mockImplementation(async () => {
    if (pingEnPanne) throw new Error('connexion refusée')
    // /ping renvoie une réponse brute, hors enveloppe { success, data }
    return { status: 'ok' } as never
  })
  vi.mocked(pdlApi.list).mockResolvedValue({
    success: true, timestamp: TS, data: [{ usage_point_id: '70000000000001' }],
  } as never)
  vi.mocked(syncApi.getStatus).mockResolvedValue(SYNCHRO_OK as never)
  vi.mocked(energyApi.getLocalOffersStatus).mockImplementation(
    async () => ({ success: true, timestamp: TS, data: offresLocales }) as never,
  )
})

describe('Page Santé : verdict global et offres locales', () => {
  it('dit « Tout est OK » quand tous les composants répondent', async () => {
    render(<Sante />)

    expect(await verdict().findByText('Tout est OK')).toBeInTheDocument()
    expect(
      verdict().getByText('Backend, planificateur de synchro, offres locales et PDL sont en forme.'),
    ).toBeInTheDocument()

    // Carte Offres locales : dernier passage réussi, bilan détaillé
    const carte = await screen.findByText('Offres locales')
    const encadre = carte.closest('div')!.parentElement as HTMLElement
    expect(within(encadre).getByText(/Dernier passage/)).toBeInTheDocument()
    expect(within(encadre).getByText('2 fournisseur(s) rafraîchi(s) · 2 grille(s) fermée(s)')).toBeInTheDocument()
  })

  it('signale l’échec du dernier passage des offres locales', async () => {
    offresLocales = {
      ...OFFRES_OK,
      finished_at: '2026-12-14T05:19:00Z',
      providers: [{ name: 'EDF', success: false, offers_created: 0, offers_updated: 0, offers_closed: 0, error: 'site injoignable' }],
      closed: null,
      error: 'Aucun fournisseur rafraîchi : EDF (site injoignable)',
    }
    render(<Sante />)

    expect(await verdict().findByText('1 anomalie détectée')).toBeInTheDocument()
    expect(verdict().getByText('À vérifier : Offres locales')).toBeInTheDocument()
    expect(
      screen.getByText('Échec du dernier passage : Aucun fournisseur rafraîchi : EDF (site injoignable)'),
    ).toBeInTheDocument()
  })

  it('ne signale rien quand les offres locales sont désactivées (miroir passerelle)', async () => {
    offresLocales = OFFRES_DESACTIVEES
    render(<Sante />)

    expect(await verdict().findByText('Tout est OK')).toBeInTheDocument()
    expect(screen.getByText('Désactivé — les prix viennent de la passerelle')).toBeInTheDocument()
    expect(verdict().queryByText(/Offres locales/)).toBeNull()
  })

  it('reste neutre juste après un démarrage (état en mémoire effacé)', async () => {
    // Le rafraîchissement du matin n'a pas encore tourné : ce n'est pas une anomalie
    offresLocales = {
      enabled: true, refreshing: false, started_at: null, finished_at: null,
      providers: [], closed: null, error: null,
    }
    render(<Sante />)

    expect(await screen.findByText('Pas encore de passage depuis le démarrage')).toBeInTheDocument()
    expect(await verdict().findByText('Tout est OK')).toBeInTheDocument()
    expect(verdict().queryByText(/Offres locales/)).toBeNull()
  })

  it('remonte le backend en panne dans le verdict', async () => {
    pingEnPanne = true
    render(<Sante />)

    expect(await verdict().findByText('1 anomalie détectée')).toBeInTheDocument()
    expect(verdict().getByText('À vérifier : Backend API')).toBeInTheDocument()
    expect(screen.getByText('Backend non joignable')).toBeInTheDocument()
  })

  it('agrège plusieurs anomalies avec le détail de chacune', async () => {
    pingEnPanne = true
    offresLocales = { ...OFFRES_OK, error: 'timeout', finished_at: null, providers: [] }
    render(<Sante />)

    expect(await verdict().findByText('2 anomalies détectées')).toBeInTheDocument()
    const detail = verdict().getByText(/À vérifier :/)
    expect(detail.textContent).toContain('Backend API')
    expect(detail.textContent).toContain('Offres locales')
  })
})
