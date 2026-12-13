import { describe, it, expect } from 'vitest'
import type { EnergyOffer } from '@/api/energy'
import { isOfferExpired, offerOptionSuffix, offerTypeLabel } from '../offers'

const NOW = new Date('2026-10-16T12:00:00Z')

const offer = (extra: Partial<EnergyOffer> = {}): EnergyOffer => ({
  id: 'o1',
  provider_id: 'p1',
  name: 'Offre',
  offer_type: 'BASE',
  subscription_price: 12,
  ...extra,
})

// MED-67 : une offre est close si elle est désactivée ou si sa période de validité est passée
describe('isOfferExpired', () => {
  it('offre active sans date de fin : en cours', () => {
    expect(isOfferExpired(offer({ is_active: true }), NOW)).toBe(false)
  })

  it('date de fin à venir : en cours', () => {
    expect(isOfferExpired(offer({ valid_to: '2026-12-31T00:00:00Z' }), NOW)).toBe(false)
  })

  it('date de fin passée : close', () => {
    expect(isOfferExpired(offer({ is_active: true, valid_to: '2026-08-01T00:00:00Z' }), NOW)).toBe(true)
  })

  it('offre désactivée : close, même sans date de fin', () => {
    expect(isOfferExpired(offer({ is_active: false }), NOW)).toBe(true)
  })
})

describe('offerTypeLabel', () => {
  it('type connu : libellé français', () => {
    expect(offerTypeLabel('HC_HP')).toBe('Heures Creuses / Pleines')
  })

  it('type inconnu : repli sur le code', () => {
    expect(offerTypeLabel('INCONNU')).toBe('INCONNU')
  })
})

// MED-159 : le nom canonique (MED-22) ne porte ni type ni option — deux offres
// Base et HC/HP d'un même fournisseur partagent le même nom dans l'interface.
describe('offerOptionSuffix', () => {
  const base = offer({ id: 'b', name: 'Ecodegen Elec', offer_type: 'BASE' })
  const hchp = offer({ id: 'h', name: 'Ecodegen Elec', offer_type: 'HC_HP' })

  it('nom homonyme affiché sous deux options : suffixe français', () => {
    expect(offerOptionSuffix(base, [base, hchp])).toBe(' — Base')
    expect(offerOptionSuffix(hchp, [base, hchp])).toBe(' — Heures Creuses / Pleines')
  })

  it('nom déjà unique : aucun suffixe', () => {
    expect(offerOptionSuffix(base, [base])).toBe('')
  })

  it('homonyme d un autre fournisseur : pas de suffixe', () => {
    const autreFournisseur = offer({ id: 'x', provider_id: 'p2', name: 'Ecodegen Elec', offer_type: 'HC_HP' })
    expect(offerOptionSuffix(base, [base, autreFournisseur])).toBe('')
  })

  it('mêmes noms et même option (deux puissances) : pas de suffixe', () => {
    const soeur = offer({ id: 'b9', name: 'Ecodegen Elec', offer_type: 'BASE' })
    expect(offerOptionSuffix(base, [base, soeur])).toBe('')
  })

  it('offre sans provider_id comparée à une liste sans provider_id : suffixe si options différentes', () => {
    const sansProvider = { name: 'Ecodegen Elec', offer_type: 'HC_HP' }
    expect(offerOptionSuffix({ name: 'Ecodegen Elec', offer_type: 'BASE' }, [sansProvider])).toBe(' — Base')
  })
})
