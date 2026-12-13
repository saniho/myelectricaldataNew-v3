import { useState } from 'react'
import { Trophy } from 'lucide-react'
import type { OfferRankingRow } from '../hooks/useOfferRanking'
import { offerOptionSuffix } from '@/utils/offers'

interface OfferRankingProps {
  rows: OfferRankingRow[]
  /** Calendriers Tempo/Zen Flex encore en chargement */
  isComputing: boolean
  originalOfferId: string
  comparisonOfferId?: string | null
  /** Puissance des offres classées (filtre de compatibilité) */
  powerKva?: number
}

const eur = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

/** Lignes affichées d'emblée : le classement complet se déplie à la demande */
const TOP = 10

const badgeBase = 'ml-2 inline-block text-xs px-2 py-0.5 rounded align-middle'

/**
 * Classement de toutes les offres compatibles : coût recalculé sur les relevés
 * réels du PDL, meilleure offre en tête, offres comparées surlignées.
 */
export function OfferRanking({
  rows,
  isComputing,
  originalOfferId,
  comparisonOfferId,
  powerKva,
}: OfferRankingProps) {
  const [showAll, setShowAll] = useState(false)

  if (isComputing) {
    return (
      <div className="rounded-xl border bg-white dark:bg-gray-800 border-gray-300 dark:border-gray-700 p-4">
        <div className="flex items-center gap-2 mb-1">
          <Trophy size={18} className="text-amber-500" />
          <h3 className="text-base font-semibold text-gray-900 dark:text-white">Classement des offres</h3>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          Calcul en cours sur vos relevés…
        </p>
      </div>
    )
  }

  if (rows.length === 0) return null

  const top = rows.slice(0, TOP)
  // Les offres comparées restent visibles même hors du top 10
  const extras = showAll
    ? []
    : rows.slice(TOP).filter(
        (row) => row.offer.id === originalOfferId || row.offer.id === comparisonOfferId
      )
  const hiddenCount = showAll ? 0 : rows.length - top.length - extras.length
  const visible = showAll ? rows : [...top, ...extras]

  // Offres homonymes affichées (Base vs HC/HP) : le suffixe d'option distingue les lignes
  const displayedOffers = visible.map((row) => row.offer)

  return (
    <div className="rounded-xl border bg-white dark:bg-gray-800 border-gray-300 dark:border-gray-700 p-4">
      <div className="flex items-center gap-2 mb-1">
        <Trophy size={18} className="text-amber-500" />
        <h3 className="text-base font-semibold text-gray-900 dark:text-white">Classement des offres</h3>
      </div>
      <p className="mb-3 text-xs text-gray-500 dark:text-gray-400">
        {rows.length} offre{rows.length > 1 ? 's' : ''} compatible{rows.length > 1 ? 's' : ''}
        {powerKva ? ` · ${powerKva} kVA` : ''} — coût recalculé sur vos relevés réels (12 mois glissants)
      </p>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400">
              <th className="py-2 pr-3">Rang</th>
              <th className="py-2 px-3">Offre</th>
              <th className="py-2 px-3 text-right">Coût sur 12 mois</th>
              <th className="py-2 pl-3 text-right">Écart vs meilleure</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => {
              const isBest = row.rank === 1
              const isOriginal = row.offer.id === originalOfferId
              const isComparison = row.offer.id === comparisonOfferId
              return (
                <tr
                  key={row.offer.id}
                  className={`border-t border-gray-100 dark:border-gray-700 ${
                    isBest ? 'bg-green-50 dark:bg-green-900/20' : ''
                  }`}
                >
                  <td className="py-2 pr-3">
                    <span
                      className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
                        isBest
                          ? 'bg-green-600 text-white'
                          : 'bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300'
                      }`}
                    >
                      {row.rank}
                    </span>
                    {isBest && (
                      <span className={`${badgeBase} bg-green-100 dark:bg-green-900/40 text-green-700 dark:text-green-300`}>
                        Meilleure
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-3">
                    <span className="font-medium text-gray-900 dark:text-gray-100">
                      {row.providerName} · {row.offer.name}
                      {offerOptionSuffix(row.offer, displayedOffers)}
                    </span>
                    {isOriginal && (
                      <span className={`${badgeBase} bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300`}>
                        sélectionnée
                      </span>
                    )}
                    {isComparison && (
                      <span className={`${badgeBase} bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-300`}>
                        comparée
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-3 text-right font-medium text-gray-900 dark:text-gray-100">
                    {eur.format(row.totalCost)}
                  </td>
                  <td
                    className={`py-2 pl-3 text-right font-semibold ${
                      row.rank === 1 || row.delta === 0
                        ? 'text-gray-400 dark:text-gray-500'
                        : 'text-red-600 dark:text-red-400'
                    }`}
                  >
                    {row.rank === 1 || row.delta === 0 ? '—' : `+${eur.format(row.delta)}/an`}
                  </td>
                </tr>
              )
            })}
            {hiddenCount > 0 && (
              <tr className="border-t border-gray-100 dark:border-gray-700">
                <td colSpan={4} className="py-2 text-center text-xs text-gray-500 dark:text-gray-400">
                  … {hiddenCount} autre{hiddenCount > 1 ? 's' : ''} offre{hiddenCount > 1 ? 's' : ''} non affichée{hiddenCount > 1 ? 's' : ''}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {hiddenCount > 0 && (
        <button
          onClick={() => setShowAll(true)}
          className="mt-3 text-sm font-medium text-primary-600 dark:text-primary-400 hover:underline"
        >
          Afficher les {rows.length} offres
        </button>
      )}
      {showAll && rows.length > TOP && (
        <button
          onClick={() => setShowAll(false)}
          className="mt-3 ml-4 text-sm font-medium text-primary-600 dark:text-primary-400 hover:underline"
        >
          Réduire au top {TOP}
        </button>
      )}
    </div>
  )
}
