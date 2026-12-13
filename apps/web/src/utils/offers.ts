/**
 * Closed offer: deactivated, or its validity period is over.
 * Same rule as the GET /energy/offers filter without include_history.
 * valid_to may be null: the API sends null for an open-ended offer.
 */
export function isOfferExpired(offer: { is_active?: boolean; valid_to?: string | null }, now: Date = new Date()): boolean {
  if (offer.is_active === false) return true
  if (offer.valid_to && new Date(offer.valid_to) < now) return true
  return false
}

/** Libellé français d'un type d'offre : aucune chaîne technique (BASE, HC_HP…) dans le DOM */
export const OFFER_TYPE_LABELS: Record<string, string> = {
  'BASE': 'Base',
  'HC_HP': 'Heures Creuses / Pleines',
  'BASE_WEEKEND': 'Week-end - Base',
  'HC_WEEKEND': 'Week-end - HC/HP',
  'HC_NUIT_WEEKEND': 'Week-end - Nuit',
  'WEEKEND': 'Week-end',
  'TEMPO': 'Tempo',
  'EJP': 'EJP',
  'SEASONAL': 'Saisonnier',
  'ZEN_FLEX': 'Zen Flex',
}

/** Type d'offre, libellé français, repli sur le code si inconnu */
export function offerTypeLabel(offerType: string): string {
  return OFFER_TYPE_LABELS[offerType] ?? offerType
}

interface OfferIdentity {
  name: string
  offer_type: string
  provider_id?: string
}

/**
 * Suffixe d'option à ajouter au nom d'une offre affichée : « — Base »,
 * « — Heures Creuses / Pleines ».
 *
 * Le nom canonique (MED-22) ne porte ni type ni option : deux offres Base et HC/HP
 * d'un même fournisseur partagent le même nom. Le suffixe n'apparaît donc que si le
 * même nom est présent, dans la liste affichée, sous deux options différentes —
 * un nom déjà unique reste intact.
 */
export function offerOptionSuffix(offer: OfferIdentity, displayed: readonly OfferIdentity[]): string {
  const duplicated = displayed.some(
    (other) =>
      other !== offer &&
      other.name === offer.name &&
      other.offer_type !== offer.offer_type &&
      (offer.provider_id === undefined || other.provider_id === undefined || other.provider_id === offer.provider_id)
  )
  return duplicated ? ` — ${offerTypeLabel(offer.offer_type)}` : ''
}
