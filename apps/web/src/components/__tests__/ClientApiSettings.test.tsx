import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { clientConfigApi } from '@/api/clientConfig'
import ClientApiSettings from '../ClientApiSettings'

vi.mock('@/api/clientConfig', () => ({
  clientConfigApi: { get: vi.fn(), update: vi.fn() },
}))

const TIMESTAMP = '2026-12-08T00:00:00Z'
const ok = <T,>(data: T) => ({ success: true as const, data, timestamp: TIMESTAMP })

const config = {
  api_url: 'https://www.v2.myelectricaldata.fr/api',
  client_id: 'cli_existant',
  client_secret_set: true,
  overridden: false,
}

describe('Connexion MyElectricalData', () => {
  beforeEach(() => {
    vi.mocked(clientConfigApi.get).mockResolvedValue(ok(config))
    vi.mocked(clientConfigApi.update).mockResolvedValue(ok({ ...config, overridden: true }))
  })

  it('affiche les réglages et le token configuré', async () => {
    render(<ClientApiSettings />)
    expect(await screen.findByDisplayValue('cli_existant')).toBeInTheDocument()
    expect(screen.getByDisplayValue(config.api_url)).toBeInTheDocument()
    expect(screen.getByText('Token configuré')).toBeInTheDocument()
  })

  it('conserve le secret quand le champ est laissé vide', async () => {
    render(<ClientApiSettings />)
    const bouton = await screen.findByRole('button', { name: 'Enregistrer' })
    fireEvent.click(bouton)
    await waitFor(() =>
      expect(clientConfigApi.update).toHaveBeenCalledWith({
        api_url: config.api_url,
        client_id: config.client_id,
      })
    )
    expect(await screen.findByText(/Réglages enregistrés/)).toBeInTheDocument()
  })

  it('transmet le nouveau secret saisi', async () => {
    render(<ClientApiSettings />)
    const secret = await screen.findByLabelText('Client secret')
    fireEvent.change(secret, { target: { value: 'secret_nouveau' } })
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }))
    await waitFor(() =>
      expect(clientConfigApi.update).toHaveBeenCalledWith(
        expect.objectContaining({ client_secret: 'secret_nouveau' })
      )
    )
  })
})
