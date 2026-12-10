import { useMemo, useState } from 'react'
import { Clock, TrendingUp, TrendingDown } from 'lucide-react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'
import { getReadings } from '@/utils/enedisMeasure'

/**
 * Comparatif des 7 derniers jours (jusqu'à hier) vs la même période l'année précédente.
 * Fonctionne pour tous les PDL ayant des données de consommation journalière.
 * Toggle Tableau / Graphique.
 */
interface Last7DaysComparisonProps {
  consumptionData: any // EnedisMeasure
}

type ViewMode = 'table' | 'chart'

function isoDate(d: Date): string {
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
}

function frDate(iso: string): string {
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

function addDays(iso: string, days: number): string {
  const d = new Date(iso + 'T12:00:00') // midi pour éviter les problèmes de fuseau horaire
  d.setUTCDate(d.getUTCDate() + days)
  return isoDate(d)
}

function yearMinusOne(iso: string): string {
  const d = new Date(iso + 'T12:00:00')
  d.setUTCFullYear(d.getUTCFullYear() - 1)
  return isoDate(d)
}

export function Last7DaysComparison({ consumptionData }: Last7DaysComparisonProps) {
  const [viewMode, setViewMode] = useState<ViewMode>('table')

  const readings = useMemo(() => {
    const all = getReadings(consumptionData)
    const byDate = new Map<string, number>()
    for (const r of all) {
      const date = r.date?.split('T')[0] || r.date
      if (!date) continue
      // Données journalières : on conserve la dernière valeur si plusieurs points par jour
      byDate.set(date, Number(r.value))
    }
    return byDate
  }, [consumptionData])

  // Fenêtre des 7 derniers jours (jusqu'à hier)
  const now = new Date()
  const yesterday = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()))
  yesterday.setUTCDate(yesterday.getUTCDate() - 1)

  const end7 = isoDate(yesterday)
  const start7 = addDays(end7, -6) // 7 jours inclus

  // Même période l'année précédente
  const endN1 = yearMinusOne(end7)
  const startN1 = yearMinusOne(start7)

  let total7 = 0
  let totalN1 = 0
  const daily7: { date: string; value: number }[] = []
  const dailyN1: { date: string; value: number }[] = []

  let d = new Date(start7 + 'T12:00:00')
  const endD = new Date(end7 + 'T12:00:00')
  while (d <= endD) {
    const iso = isoDate(d)
    const v = readings.get(iso) ?? 0
    daily7.push({ date: iso, value: v })
    total7 += v
    d.setUTCDate(d.getUTCDate() + 1)
  }

  d = new Date(startN1 + 'T12:00:00')
  const endD1 = new Date(endN1 + 'T12:00:00')
  while (d <= endD1) {
    const iso = isoDate(d)
    const v = readings.get(iso) ?? 0
    dailyN1.push({ date: iso, value: v })
    totalN1 += v
    d.setUTCDate(d.getUTCDate() + 1)
  }

  const toKWh = (wh: number) => wh / 1000

  const hasData = total7 > 0 || totalN1 > 0
  const variation = totalN1 > 0 ? ((total7 - totalN1) / totalN1) * 100 : total7 > 0 ? 100 : 0

  if (!hasData) {
    return null
  }

  const isUp = variation >= 0
  const trendIcon = isUp ? <TrendingUp size={14} className="text-emerald-500" /> : <TrendingDown size={14} className="text-red-500" />
  const trendColor = isUp ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'

  const chartData = daily7.map((day, i) => ({
    date: frDate(day.date),
    '7 derniers jours': toKWh(day.value),
    'Même jour N-1': toKWh(dailyN1[i].value),
  }))

  return (
    <section className="mt-6 rounded-xl shadow-md border bg-white dark:bg-gray-800 border-gray-300 dark:border-gray-700 overflow-hidden">
      {/* En-tête avec toggle Tableau / Graphique */}
      <div className="flex items-center justify-between p-6 border-b border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-700/50">
        <div className="flex items-center gap-2">
          <Clock size={20} className="text-indigo-500 dark:text-indigo-400" />
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white">7 derniers jours vs l'an dernier</h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs font-medium text-gray-600 dark:text-gray-400 uppercase tracking-wider">
            {frDate(start7)} → {frDate(end7)}
          </span>
          <div className="flex items-center gap-1 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
            <button
              onClick={() => setViewMode('table')}
              className={`px-3 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'table'
                  ? 'bg-indigo-600 text-white'
                  : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700'
              }`}
            >
              Tableau
            </button>
            <button
              onClick={() => setViewMode('chart')}
              className={`px-3 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'chart'
                  ? 'bg-indigo-600 text-white'
                  : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700'
              }`}
            >
              Graphique
            </button>
          </div>
        </div>
      </div>

      {/* Cartes de totaux */}
      <div className="px-6 pb-4 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-4">
            <p className="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">7 derniers jours</p>
            <p className="text-2xl font-bold text-gray-900 dark:text-white">{toKWh(total7).toFixed(1)} kWh</p>
            <p className="text-xs text-gray-500 dark:text-gray-400">{daily7.length} jour(s)</p>
          </div>
          <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-4">
            <p className="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Même période N-1</p>
            <p className="text-2xl font-bold text-gray-900 dark:text-white">{toKWh(totalN1).toFixed(1)} kWh</p>
            <p className="text-xs text-gray-500 dark:text-gray-400">{frDate(startN1)} → {frDate(endN1)}</p>
          </div>
          <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-4 flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Évolution</p>
              <p className={`text-lg font-bold ${trendColor}`}>
                {variation >= 0 ? '+' : ''}{variation.toFixed(1)}%
              </p>
            </div>
            <div className="flex items-center gap-1 mt-2">
              {trendIcon}
              <span className="text-xs font-medium text-gray-600 dark:text-gray-400">
                {isUp ? 'à la hausse' : 'à la baisse'} vs N-1
              </span>
            </div>
          </div>
        </div>

        {/* Vue Tableau */}
        {viewMode === 'table' && (
          <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-50 dark:bg-gray-700/50 text-left text-xs uppercase tracking-wider text-gray-500 dark:text-gray-400 border-b border-gray-100 dark:border-gray-700">
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3 text-right">7 derniers jours</th>
                  <th className="px-4 py-3 text-right">Même jour N-1</th>
                  <th className="px-4 py-3 text-right">Écart</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
                {daily7.map((day, i) => {
                  const n1 = dailyN1[i]
                  const ecart = n1.value > 0 ? ((day.value - n1.value) / n1.value) * 100 : day.value > 0 ? 100 : 0
                  const ecartColor = ecart >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'
                  return (
                    <tr key={day.date} className="hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
                      <td className="px-4 py-3 text-gray-900 dark:text-white">{frDate(day.date)}</td>
                      <td className="px-4 py-3 text-right text-gray-900 dark:text-white">{toKWh(day.value).toFixed(1)} kWh</td>
                      <td className="px-4 py-3 text-right text-gray-600 dark:text-gray-400">{toKWh(n1.value).toFixed(1)} kWh</td>
                      <td className="px-4 py-3 text-right">
                        <span className={`font-semibold ${ecartColor}`}>
                          {ecart >= 0 ? '+' : ''}{ecart.toFixed(1)}%
                        </span>
                      </td>
                    </tr>
                  )
                })}
                <tr className="bg-gray-50 dark:bg-gray-700/30 font-semibold text-gray-900 dark:text-white">
                  <td className="px-4 py-3">Total</td>
                  <td className="px-4 py-3 text-right">{toKWh(total7).toFixed(1)} kWh</td>
                  <td className="px-4 py-3 text-right text-gray-600 dark:text-gray-400">{toKWh(totalN1).toFixed(1)} kWh</td>
                  <td className="px-4 py-3 text-right">
                    <span className={`font-semibold ${trendColor}`}>
                      {variation >= 0 ? '+' : ''}{variation.toFixed(1)}%
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        {/* Vue Graphique */}
        {viewMode === 'chart' && (
          <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
            <div className="h-[320px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} barCategoryGap={10}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} className="dark:stroke-gray-700" />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: '#6b7280' }}
                    axisLine={false}
                    tickLine={false}
                    padding={{ left: 5, right: 5 }}
                    className="dark:text-gray-400"
                  />
                  <YAxis
                    tick={{ fontSize: 11, fill: '#6b7280' }}
                    axisLine={false}
                    tickLine={false}
                    width={50}
                    className="dark:text-gray-400"
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#ffffff',
                      border: '1px solid #e5e7eb',
                      borderRadius: '8px',
                      color: '#111827',
                    }}
                    itemStyle={{ color: '#111827', fontWeight: 600 }}
                    labelStyle={{ color: '#6b7280', fontSize: 12 }}
                    separator=" : "
                  />
                  <Legend verticalAlign="top" align="center" height={36} />
                  <Bar dataKey="7 derniers jours" fill="#2563eb" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Même jour N-1" fill="#94a3b8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="mt-3 text-xs text-gray-500 dark:text-gray-400 text-center">
              Bleu : 7 derniers jours • Gris : même jour l'année précédente
            </p>
          </div>
        )}
      </div>
    </section>
  )
}
