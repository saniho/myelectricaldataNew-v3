import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { OfferComparisonDuel } from '../OfferComparisonDuel'
import type { SelectedOfferWithProvider, YearlyCost } from '../../types/euro.types'

const BASE_OFFER: SelectedOfferWithProvider = {
  id: 'base-2026',
  provider_id: 'edf',
  providerName: 'EDF',
  name: 'Vert Elec',
  offer_type: 'BASE',
  subscription_price: 12.5,
  base_price: 0.2,
  power_kva: 9,
}

const HC_HP_OFFER: SelectedOfferWithProvider = {
  id: 'hchp-2026',
  provider_id: 'total',
  providerName: 'TotalEnergies',
  name: 'Heures Calmes',
  offer_type: 'HC_HP',
  subscription_price: 14,
  hc_price: 0.18,
  hp_price: 0.22,
  power_kva: 9,
}

const TEMPO_OFFER: SelectedOfferWithProvider = {
  id: 'tempo-2026',
  provider_id: 'edf',
  providerName: 'EDF',
  name: 'Tempo',
  offer_type: 'TEMPO',
  subscription_price: 15,
  tempo_blue_hc: 0.1297,
  tempo_blue_hp: 0.1579,
  tempo_white_hc: 0.1579,
  tempo_white_hp: 0.1899,
  tempo_red_hc: 0.1899,
  tempo_red_hp: 0.7562,
  power_kva: 9,
}

const yearly = (totalCost: number): YearlyCost => ({
  year: '2026',
  periodLabel: '12/11/2025 - 11/11/2026',
  months: [],
  totalKwh: 6000,
  hcKwh: 2000,
  hpKwh: 4000,
  totalCost,
  consumptionCost: totalCost - 150,
  subscriptionCost: 150,
  hcCost: 0,
  hpCost: 0,
  days: 365,
  avgDailyCost: totalCost / 365,
  avgMonthlyCost: totalCost / 12,
  avgMonthlyKwh: 500,
})

const rowOf = (label: string) => screen.getByText(label).closest('tr') as HTMLElement

const renderDuel = (props: Partial<Parameters<typeof OfferComparisonDuel>[0]> = {}) =>
  render(
    <OfferComparisonDuel
      originalOffer={BASE_OFFER}
      comparisonOffer={HC_HP_OFFER}
      {...props}
    />,
  )

// Face à face tarifaire : deux grilles côte à côte, écart par composant, coût 12 mois
describe('OfferComparisonDuel', () => {
  it('affiche les deux offres en colonnes (sélectionnée / comparée)', () => {
    renderDuel()

    expect(screen.getByText('Face à face tarifaire')).toBeInTheDocument()
    expect(screen.getByText(/EDF · Vert Elec/)).toBeInTheDocument()
    expect(screen.getByText(/TotalEnergies · Heures Calmes/)).toBeInTheDocument()
  })

  it('union des composants : prix kWh côté BASE, HC/HP côté offre comparée, prix unique en HC/HP pour BASE', () => {
    renderDuel()

    // Prix kWh : renseigné sur l'offre BASE seulement (pas de prix unique côté HC/HP)
    const baseRow = rowOf('Prix kWh')
    expect(baseRow).toHaveTextContent('20.00 c€')
    expect(baseRow).toHaveTextContent('—')

    // Prix unique en HC/HP pour BASE, abonnement affiché en €/mois des deux côtés
    const hcRow = rowOf('Heures creuses')
    expect(hcRow).toHaveTextContent('20.00 c€')
    expect(hcRow).toHaveTextContent('18.00 c€')

    const hpRow = rowOf('Heures pleines')
    expect(hpRow).toHaveTextContent('20.00 c€')
    expect(hpRow).toHaveTextContent('22.00 c€')

    const subRow = rowOf('Abonnement')
    expect(subRow).toHaveTextContent('12,50 €/mois')
    expect(subRow).toHaveTextContent('14,00 €/mois')
  })

  it('écart par composant : vert si l’offre comparée est moins chère, rouge si elle est plus chère', () => {
    renderDuel()

    // 18 c€ − 20 c€ = −2.00 c€ (comparée moins chère)
    expect(rowOf('Heures creuses')).toHaveTextContent('-2.00 c€')
    expect(rowOf('Heures creuses').querySelector('td:last-child')).toHaveClass('text-green-600')

    // 14 €/mois − 12.50 €/mois = +1.50 €/mois (comparée plus chère, virgule fr-FR)
    expect(rowOf('Abonnement')).toHaveTextContent('+1,50 €/mois')
    expect(rowOf('Abonnement').querySelector('td:last-child')).toHaveClass('text-red-600')

    // Prix kWh sans écart (composant absent de l'autre offre)
    expect(rowOf('Prix kWh').querySelector('td:last-child')).toHaveTextContent('—')
  })

  it('ligne de coût sur 12 mois avec l’écart annuel quand les deux calculs existent', () => {
    renderDuel({
      originalYearlyCosts: [yearly(1200)],
      comparisonYearlyCosts: [yearly(1100)],
    })

    expect(screen.getByText('Coût sur 12 mois')).toBeInTheDocument()
    const footRow = screen.getByText('Coût sur 12 mois').closest('tr') as HTMLElement
    expect(footRow).toHaveTextContent('1 200')
    expect(footRow).toHaveTextContent('1 100')
    // 1100 − 1200 = −100 €/an : l'offre comparée coûte moins cher
    expect(footRow).toHaveTextContent('-100')
    expect(footRow.querySelector('td:last-child')).toHaveClass('text-green-600')
    // Période rappelée en légende
    expect(screen.getByText(/12\/11\/2025 - 11\/11\/2026/)).toBeInTheDocument()
  })

  it('pas de ligne annuelle sans coûts calculés', () => {
    renderDuel()

    expect(screen.queryByText('Coût sur 12 mois')).not.toBeInTheDocument()
    // La légende sans période reste présente
    expect(screen.getByText(/offre comparée − offre sélectionnée/)).toBeInTheDocument()
  })

  it('offres TEMPO : grille des jours HC/HP comparée ligne à ligne', () => {
    renderDuel({ originalOffer: TEMPO_OFFER, comparisonOffer: TEMPO_OFFER })

    expect(rowOf('Jour Rouge · HP')).toHaveTextContent('75.62 c€')
    expect(rowOf('Jour Bleu · HC')).toHaveTextContent('12.97 c€')
    // Même offre des deux côtés : écart nul, ni vert ni rouge
    expect(rowOf('Jour Bleu · HC').querySelector('td:last-child')).toHaveTextContent('0.00 c€')
    expect(rowOf('Jour Bleu · HC').querySelector('td:last-child')).toHaveClass('text-gray-500')
  })
})
