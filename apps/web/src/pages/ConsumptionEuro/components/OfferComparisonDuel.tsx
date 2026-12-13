import { ArrowLeftRight } from 'lucide-react'
import type { SelectedOfferWithProvider, YearlyCost } from '../types/euro.types'
import { getZenFlexDayPrices, isZenFlexOffer } from '@/utils/zenFlex'
import { isSinglePriceOption } from '@/utils/offpeakHours'
import { offerOptionSuffix } from '@/utils/offers'

interface OfferComparisonDuelProps {
  /** Offre du PDL (colonne « ma offre ») */
  originalOffer: SelectedOfferWithProvider
  /** Offre choisie pour la comparaison (colonne ambre) */
  comparisonOffer: SelectedOfferWithProvider
  /** Coûts recalculés avec les prix de l'offre du PDL (vide si hors comparaison) */
  originalYearlyCosts?: YearlyCost[]
  /** Coûts recalculés avec les prix de l'offre de comparaison */
  comparisonYearlyCosts?: YearlyCost[]
}

/** Prix en €/kWh (ou €/mois) : null si non renseigné (0 = tarif absent, comme OfferPricingCard) */
const num = (value: number | string | undefined | null): number | null => {
  if (value === undefined || value === null || value === '') return null
  const parsed = typeof value === 'string' ? parseFloat(value) : value
  return Number.isNaN(parsed) || parsed <= 0 ? null : parsed
}

/** Prix génériques (BASE, HC/HP…) : les offres Zen Flex se facturent via leurs grilles Éco/Sobriété */
const generic = (offer: SelectedOfferWithProvider, field: 'base_price' | 'hc_price' | 'hp_price'): number | null =>
  isZenFlexOffer(offer) ? null : num(offer[field])

/**
 * Heures creuses/pleines : prix HC/HP brut, ou prix kWh pour une offre à prix unique
 * (BASE, BASE_WEEKEND) — le moteur de calcul facture ces heures au prix unique.
 */
const offpeakPart = (offer: SelectedOfferWithProvider, field: 'hc_price' | 'hp_price'): number | null => {
  if (isZenFlexOffer(offer)) return null
  return num(offer[field]) ?? (isSinglePriceOption(offer.offer_type) ? num(offer.base_price) : null)
}

const zenPart = (
  offer: SelectedOfferWithProvider,
  day: 'ECO' | 'SOBRIETE',
  part: 'hcPrice' | 'hpPrice'
): number | null => (isZenFlexOffer(offer) ? num(getZenFlexDayPrices(offer, day)[part]) : null)

type Unit = 'kwh' | 'month' | 'year'

interface TariffRow {
  key: string
  label: string
  unit: Unit
  get: (offer: SelectedOfferWithProvider) => number | null
}

/** Composants tarifaires candidates : une ligne s'affiche si au moins une des deux offres la renseigne */
const ROW_DEFS: TariffRow[] = [
  { key: 'base', label: 'Prix kWh', unit: 'kwh', get: (o) => generic(o, 'base_price') },
  { key: 'hc', label: 'Heures creuses', unit: 'kwh', get: (o) => offpeakPart(o, 'hc_price') },
  { key: 'hp', label: 'Heures pleines', unit: 'kwh', get: (o) => offpeakPart(o, 'hp_price') },
  { key: 'blue_hc', label: 'Jour Bleu · HC', unit: 'kwh', get: (o) => num(o.tempo_blue_hc) },
  { key: 'blue_hp', label: 'Jour Bleu · HP', unit: 'kwh', get: (o) => num(o.tempo_blue_hp) },
  { key: 'white_hc', label: 'Jour Blanc · HC', unit: 'kwh', get: (o) => num(o.tempo_white_hc) },
  { key: 'white_hp', label: 'Jour Blanc · HP', unit: 'kwh', get: (o) => num(o.tempo_white_hp) },
  { key: 'red_hc', label: 'Jour Rouge · HC', unit: 'kwh', get: (o) => num(o.tempo_red_hc) },
  { key: 'red_hp', label: 'Jour Rouge · HP', unit: 'kwh', get: (o) => num(o.tempo_red_hp) },
  { key: 'ejp_normal', label: 'Jour normal', unit: 'kwh', get: (o) => num(o.ejp_normal) },
  { key: 'ejp_peak', label: 'Jour pointe', unit: 'kwh', get: (o) => num(o.ejp_peak) },
  { key: 'eco_hc', label: 'HC Éco / Bonus', unit: 'kwh', get: (o) => zenPart(o, 'ECO', 'hcPrice') },
  { key: 'eco_hp', label: 'HP Éco / Bonus', unit: 'kwh', get: (o) => zenPart(o, 'ECO', 'hpPrice') },
  { key: 'sob_hc', label: 'HC Sobriété', unit: 'kwh', get: (o) => zenPart(o, 'SOBRIETE', 'hcPrice') },
  { key: 'sob_hp', label: 'HP Sobriété', unit: 'kwh', get: (o) => zenPart(o, 'SOBRIETE', 'hpPrice') },
  { key: 'hc_weekend', label: 'HC week-end', unit: 'kwh', get: (o) => num(o.hc_price_weekend) },
  { key: 'hp_weekend', label: 'HP week-end', unit: 'kwh', get: (o) => num(o.hp_price_weekend) },
  { key: 'base_weekend', label: 'Prix kWh week-end', unit: 'kwh', get: (o) => num(o.base_price_weekend) },
  { key: 'hc_winter', label: 'HC hiver', unit: 'kwh', get: (o) => num(o.hc_price_winter) },
  { key: 'hp_winter', label: 'HP hiver', unit: 'kwh', get: (o) => num(o.hp_price_winter) },
  { key: 'hc_summer', label: 'HC été', unit: 'kwh', get: (o) => num(o.hc_price_summer) },
  { key: 'hp_summer', label: 'HP été', unit: 'kwh', get: (o) => num(o.hp_price_summer) },
  { key: 'peak_day', label: 'Jour de pointe', unit: 'kwh', get: (o) => num(o.peak_day_price) },
  { key: 'subscription', label: 'Abonnement', unit: 'month', get: (o) => num(o.subscription_price) },
]

const eur = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

const formatValue = (value: number | null, unit: Unit): string => {
  if (value === null) return '—'
  if (unit === 'kwh') return `${(value * 100).toFixed(2)} c€`
  if (unit === 'month') return `${eur.format(value)}/mois`
  return eur.format(value)
}

/** Écart = offre comparée − offre sélectionnée */
const formatDelta = (delta: number, unit: Unit): string => {
  const sign = delta > 0 ? '+' : ''
  if (unit === 'kwh') return `${sign}${(delta * 100).toFixed(2)} c€`
  if (unit === 'month') return `${sign}${eur.format(delta)}/mois`
  return `${sign}${eur.format(delta)}/an`
}

/** En comparaison, l'offre la plus chère est en rouge, la moins chère en vert */
const deltaClass = (delta: number): string =>
  delta > 0
    ? 'text-red-600 dark:text-red-400'
    : delta < 0
      ? 'text-green-600 dark:text-green-400'
      : 'text-gray-500 dark:text-gray-400'

/**
 * Face à face tarifaire : les deux offres côte à côte, ligne par ligne,
 * avec l'écart pour chaque composant et le coût sur 12 mois de la
 * consommation réelle recalculé avec chaque grille de prix.
 */
export function OfferComparisonDuel({
  originalOffer,
  comparisonOffer,
  originalYearlyCosts,
  comparisonYearlyCosts,
}: OfferComparisonDuelProps) {
  const originalValues = new Map(ROW_DEFS.map((row) => [row.key, row.get(originalOffer)]))
  const comparisonValues = new Map(ROW_DEFS.map((row) => [row.key, row.get(comparisonOffer)]))

  // Une ligne n'apparaît que si au moins une des deux offres porte ce composant
  const rows = ROW_DEFS.filter(
    (row) => originalValues.get(row.key) !== null || comparisonValues.get(row.key) !== null
  )

  const originalAnnual = originalYearlyCosts?.[0]
  const comparisonAnnual = comparisonYearlyCosts?.[0]
  const annualDelta =
    originalAnnual && comparisonAnnual ? comparisonAnnual.totalCost - originalAnnual.totalCost : null

  // Deux colonnes homonymes (Base vs HC/HP) : suffixe d'option pour les distinguer
  const homonyms = [originalOffer, comparisonOffer]
  const originalSuffix = offerOptionSuffix(originalOffer, homonyms)
  const comparisonSuffix = offerOptionSuffix(comparisonOffer, homonyms)

  return (
    <div className="rounded-xl border bg-white dark:bg-gray-800 border-gray-300 dark:border-gray-700 p-4">
      <div className="flex items-center gap-2 mb-3">
        <ArrowLeftRight size={18} className="text-blue-500" />
        <h3 className="text-base font-semibold text-gray-900 dark:text-white">Face à face tarifaire</h3>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide">
              <th className="py-2 pr-3 text-gray-500 dark:text-gray-400">Composant</th>
              <th className="py-2 px-3 text-blue-600 dark:text-blue-400">
                {originalOffer.providerName} · {originalOffer.name}{originalSuffix}
                <div className="font-normal normal-case text-gray-500 dark:text-gray-400">sélectionnée</div>
              </th>
              <th className="py-2 px-3 text-amber-600 dark:text-amber-400">
                {comparisonOffer.providerName} · {comparisonOffer.name}{comparisonSuffix}
                <div className="font-normal normal-case text-gray-500 dark:text-gray-400">comparée</div>
              </th>
              <th className="py-2 pl-3 text-right text-gray-500 dark:text-gray-400">Écart</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const originalValue = originalValues.get(row.key) ?? null
              const comparisonValue = comparisonValues.get(row.key) ?? null
              // Composant absent d'une offre : pas d'écart calculable
              const delta =
                originalValue !== null && comparisonValue !== null
                  ? comparisonValue - originalValue
                  : null
              return (
                <tr key={row.key} className="border-t border-gray-100 dark:border-gray-700">
                  <td className="py-2 pr-3 text-gray-600 dark:text-gray-300">{row.label}</td>
                  <td className="py-2 px-3 font-medium text-gray-900 dark:text-gray-100">
                    {formatValue(originalValue, row.unit)}
                  </td>
                  <td className="py-2 px-3 font-medium text-gray-900 dark:text-gray-100">
                    {formatValue(comparisonValue, row.unit)}
                  </td>
                  <td className={`py-2 pl-3 text-right font-semibold ${delta !== null ? deltaClass(delta) : 'text-gray-400 dark:text-gray-500'}`}>
                    {delta !== null ? formatDelta(delta, row.unit) : '—'}
                  </td>
                </tr>
              )
            })}
          </tbody>
          {annualDelta !== null && originalAnnual && comparisonAnnual && (
            <tfoot>
              <tr className="border-t-2 border-gray-200 dark:border-gray-600">
                <td className="py-3 pr-3 font-semibold text-gray-900 dark:text-white">
                  Coût sur 12 mois
                  <div className="text-xs font-normal text-gray-500 dark:text-gray-400">consommation réelle</div>
                </td>
                <td className="py-3 px-3 font-semibold text-gray-900 dark:text-white">
                  {eur.format(originalAnnual.totalCost)}
                </td>
                <td className="py-3 px-3 font-semibold text-gray-900 dark:text-white">
                  {eur.format(comparisonAnnual.totalCost)}
                </td>
                <td className={`py-3 pl-3 text-right font-bold ${deltaClass(annualDelta)}`}>
                  {formatDelta(annualDelta, 'year')}
                </td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>

      <p className="mt-3 text-xs text-gray-500 dark:text-gray-400">
        Écart = offre comparée − offre sélectionnée :{' '}
        <span className="text-green-600 dark:text-green-400">vert</span> = moins cher,{' '}
        <span className="text-red-600 dark:text-red-400">rouge</span> = plus cher.
        {originalAnnual && (
          <> Coûts calculés sur vos relevés réels — {originalAnnual.periodLabel}.</>
        )}
      </p>
    </div>
  )
}
