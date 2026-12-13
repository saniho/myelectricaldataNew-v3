import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { EnergyOffer } from '@/api/energy'
import type { OfferRankingRow } from '../../hooks/useOfferRanking'
import { OfferRanking } from '../OfferRanking'

const offer = (id: string, name: string): EnergyOffer => ({
  id,
  provider_id: 'p1',
  name,
  offer_type: 'BASE',
  subscription_price: 12,
  base_price: 0.2,
  power_kva: 9,
  is_active: true,
})

const row = (rank: number, offerId: string, name: string, totalCost: number, delta: number): OfferRankingRow => ({
  offer: offer(offerId, name),
  providerName: 'Fournisseur Test',
  totalCost,
  delta,
  rank,
  periodLabel: '14/11/2025 - 13/11/2026',
})

const ROWS: OfferRankingRow[] = [
  row(1, 'best', 'Moins cher', 100, 0),
  row(2, 'mid', 'Moyen', 150, 50),
  row(3, 'high', 'Cher', 200, 100),
]

describe('OfferRanking : classement de toutes les offres compatibles', () => {
  it('affiche la meilleure offre en tête avec le badge et l’écart des autres', () => {
    render(<OfferRanking rows={ROWS} isComputing={false} originalOfferId="high" comparisonOfferId="mid" />)

    expect(screen.getByText('Classement des offres')).toBeDefined()
    expect(screen.getByText(/3 offres compatibles/)).toBeDefined()

    const best = screen.getByText(
      (_content, el) => el?.tagName === 'TD' && !!el.textContent?.includes('Moins cher')
    ).closest('tr')
    expect(best?.textContent).toContain('Meilleure')
    expect(best?.textContent).toContain('100,00')

    // Les deux offres comparées sont surlignées
    expect(screen.getByText('sélectionnée')).toBeDefined()
    expect(screen.getByText('comparée')).toBeDefined()

    // Écart vs meilleure offre formaté en €/an
    const deltas = screen.getAllByText((_c, el) => el?.tagName === 'TD' && /\+\d+,\d{2}\s€\/an/.test(el.textContent || ''))
    expect(deltas.length).toBeGreaterThanOrEqual(1)
  })

  it('masque le classement sans données', () => {
    const { container } = render(
      <OfferRanking rows={[]} isComputing={false} originalOfferId="a" />
    )
    expect(container.textContent).toBe('')
  })

  it('indique un calcul en cours tant que les calendriers Tempo/Zen Flex ne sont pas servis', () => {
    render(<OfferRanking rows={[]} isComputing originalOfferId="a" />)
    expect(screen.getByText('Calcul en cours sur vos relevés…')).toBeDefined()
  })

  it('affiche 10 lignes puis propose de tout déplier', () => {
    const many = Array.from({ length: 14 }, (_, i) =>
      row(i + 1, `o${i}`, `Offre ${i + 1}`, 100 + i, i)
    )
    many[0].offer.id = 'o0'
    render(
      <OfferRanking rows={many} isComputing={false} originalOfferId="o13" comparisonOfferId="o12" />
    )

    // Top 10 + les 2 offres comparées hors top (o12, o13) + ligne « non affichées » (o10, o11)
    expect(screen.getByText((_c, el) => el?.tagName === 'TD' && /2 autres offres non affichées/.test(el.textContent || ''))).toBeDefined()

    fireEvent.click(screen.getByText('Afficher les 14 offres'))
    expect(screen.getByText((_c, el) => el?.tagName === 'SPAN' && !!el.textContent?.includes('Offre 14'))).toBeDefined()
    expect(screen.queryByText((_c, el) => el?.tagName === 'TD' && /autres offres non affichées/.test(el.textContent || ''))).toBeNull()

    fireEvent.click(screen.getByText('Réduire au top 10'))
    expect(screen.getByText((_c, el) => el?.tagName === 'TD' && /2 autres offres non affichées/.test(el.textContent || ''))).toBeDefined()
  })
})
