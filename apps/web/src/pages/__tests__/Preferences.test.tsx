import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import Preferences from '../Preferences'

vi.mock('@/components/AnalysisPeriodSettings', () => ({
  default: () => <div>Réglages de période d’analyse</div>,
}))

vi.mock('@/components/ClientApiSettings', () => ({
  default: () => <div>Connexion MyElectricalData</div>,
}))

describe('Préférences', () => {
  it('affiche le thème et les réglages de période d’analyse', () => {
    render(<Preferences />)
    expect(screen.getByText('Réglages de période d’analyse')).toBeInTheDocument()
    expect(screen.getByText('Connexion MyElectricalData')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Thème', level: 2 })).toBeInTheDocument()
  })
})
