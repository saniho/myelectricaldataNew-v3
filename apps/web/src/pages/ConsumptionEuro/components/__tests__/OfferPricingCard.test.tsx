import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { OfferPricingCard } from '../OfferPricingCard'
import type { SelectedOfferWithProvider } from '../../types/euro.types'

const CLOSED_OFFER: SelectedOfferWithProvider = {
  id: 'ecodigo-2025',
  provider_id: 'ecodigo',
  providerName: 'Ecodigo',
  name: 'Ecodigo 2025',
  offer_type: 'BASE',
  subscription_price: 12,
  base_price: 0.2,
  power_kva: 6,
  is_active: true,
  valid_to: '2026-08-01T00:00:00Z',
}

const renderCard = (props: Partial<Parameters<typeof OfferPricingCard>[0]> = {}) =>
  render(
    <MemoryRouter>
      <OfferPricingCard selectedOffer={CLOSED_OFFER} {...props} />
    </MemoryRouter>,
  )

// MED-67 : badge de l'offre close du PDL, avec un lien pour en changer
describe('OfferPricingCard : offre close', () => {
  it('affiche la date de fin (jour UTC) et un lien vers le tableau de bord', () => {
    renderCard({ isOfferClosed: true })

    expect(screen.getByText(/Offre close depuis le 01\/08\/2026/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: "changer d'offre" })).toHaveAttribute('href', '/dashboard')
  })

  it('offre close sans date de fin : libellé court', () => {
    renderCard({ isOfferClosed: true, selectedOffer: { ...CLOSED_OFFER, is_active: false, valid_to: undefined } })

    expect(screen.getByText(/^Offre close/)).toBeInTheDocument()
    expect(screen.queryByText(/depuis le/)).not.toBeInTheDocument()
  })

  it('le clic sur le lien ne déplie pas la carte', () => {
    renderCard({ isOfferClosed: true })

    fireEvent.click(screen.getByRole('link', { name: "changer d'offre" }))
    expect(screen.getByText('Détails')).toBeInTheDocument()
  })

  it('offre en cours : pas de badge', () => {
    renderCard()

    expect(screen.queryByText(/Offre close/)).not.toBeInTheDocument()
  })
})

const COMPATIBLES = [
  { id: 'b', provider_id: 'p1', name: 'Ecodegen Elec', offer_type: 'BASE', subscription_price: 12, power_kva: 6 },
  { id: 'h', provider_id: 'p1', name: 'Ecodegen Elec', offer_type: 'HC_HP', subscription_price: 12, power_kva: 6 },
  { id: 'o', provider_id: 'p2', name: 'Octopus UFC', offer_type: 'BASE', subscription_price: 10, power_kva: 6 },
]

const FOURNISSEURS = [
  { id: 'p1', name: 'Ecodegen' },
  { id: 'p2', name: 'Octopus' },
]

const renderComparateur = (props: Partial<Parameters<typeof OfferPricingCard>[0]> = {}) =>
  renderCard({
    defaultExpanded: true,
    onComparisonChange: () => {},
    compatibleOffers: COMPATIBLES,
    providers: FOURNISSEURS,
    originalOffer: CLOSED_OFFER,
    ...props,
  })

// MED-159 : filtre de la liste « Comparer avec une autre offre » + options en français
describe('OfferPricingCard : comparateur', () => {
  const ouvrirComparateur = () => {
    fireEvent.click(screen.getByText('Comparer avec une autre offre'))
    return screen.getByPlaceholderText('Filtrer une offre…')
  }
  /** Éléments dont le texte contient la chaîne (les noms sont suffixés de leur option) */
  const contenant = (texte: string) =>
    screen.queryAllByText((_c, el) => !!el?.textContent?.includes(texte) && !el.textContent.includes('\n'))

  it('filtre les offres en tapant le début du nom', () => {
    renderComparateur()
    const champ = ouvrirComparateur()

    expect(contenant('Ecodegen Elec').length).toBeGreaterThan(0)
    expect(contenant('Octopus UFC').length).toBeGreaterThan(0)

    fireEvent.change(champ, { target: { value: 'octo' } })
    expect(contenant('Ecodegen Elec')).toHaveLength(0)
    expect(contenant('Octopus UFC').length).toBeGreaterThan(0)
  })

  it('filtre aussi sur le nom du fournisseur', () => {
    renderComparateur()
    const champ = ouvrirComparateur()

    fireEvent.change(champ, { target: { value: 'ecodegen' } })
    expect(contenant('Octopus UFC')).toHaveLength(0)
    expect(contenant('Ecodegen Elec').length).toBeGreaterThan(0)
  })

  it('aucun résultat : message explicite', () => {
    renderComparateur()
    const champ = ouvrirComparateur()

    fireEvent.change(champ, { target: { value: 'zzz' } })
    expect(screen.getByText(/Aucune offre ne correspond à « zzz »/)).toBeInTheDocument()
  })

  it('les offres homonymes Base et HC/HP portent leur option en français', () => {
    renderComparateur()
    ouvrirComparateur()

    expect(screen.getByText('Ecodegen Elec — Base')).toBeInTheDocument()
    expect(screen.getByText('Ecodegen Elec — Heures Creuses / Pleines')).toBeInTheDocument()
    // Aucune chaîne technique dans le DOM
    expect(screen.queryByText('HC_HP')).not.toBeInTheDocument()
  })
})
