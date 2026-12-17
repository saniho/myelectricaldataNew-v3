import { useEffect, useMemo, useState } from 'react'
import { CalendarRange, TrendingDown, TrendingUp } from 'lucide-react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'
import { getIntervalLength, getReadings, getUnit, readingEnergyWh } from '@/utils/enedisMeasure'

/**
 * Comparatif des 7 derniers jours (jusqu'à hier) avec deux références alignées
 * jour par jour :
 *  - la semaine précédente (même fenêtre décalée de 7 jours) ;
 *  - la même période l'année précédente (N-1).
 *
 * Le sélecteur choisit la ou les références affichées à côté des 7 derniers jours,
 * le tout en courbe (références en pointillés pour les distinguer).
 * Aucun appel API supplémentaire : tout est calculé depuis la mesure journalière
 * déjà en cache (3 ans de données).
 */

/** Références comparables aux 7 derniers jours */
export type SevenDaysReference = 'week' | 'year'

/** Sélecteur de références affichées dans le graphique */
export type SevenDaysMode = SevenDaysReference | 'both'

interface Last7DaysChartProps {
  consumptionData: any // EnedisMeasure journalière
}

interface ChartRow {
  key: string
  /** Jour de la semaine de la fenêtre courante (« lun. », « mar. »…) : axe du graphique */
  day: string
  current: number
  currentLabel: string
  week?: number
  weekLabel?: string
  year?: number
  yearLabel?: string
}

/** Date locale au format YYYY-MM-DD */
function isoDate(date: Date): string {
  return (
    date.getFullYear() +
    '-' +
    String(date.getMonth() + 1).padStart(2, '0') +
    '-' +
    String(date.getDate()).padStart(2, '0')
  )
}

/** Date au format français court JJ/MM */
function frDate(iso: string): string {
  const [, month, day] = iso.split('-')
  return `${day}/${month}`
}

/** Décale une date ISO de `days` jours (calcul en local à midi, jamais en UTC) */
function addDays(iso: string, days: number): string {
  const date = new Date(iso + 'T12:00:00')
  date.setDate(date.getDate() + days)
  return isoDate(date)
}

/**
 * Même date l'année précédente, en restant dans le même mois :
 * 29/02 → 28/02, sinon setFullYear déborde sur mars et décale la comparaison d'un jour.
 */
function yearMinusOne(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  const maxDay = new Date(year - 1, month, 0).getDate()
  const previousYear = String(year - 1).padStart(4, '0')
  return `${previousYear}-${String(month).padStart(2, '0')}-${String(Math.min(day, maxDay)).padStart(2, '0')}`
}

/** Libellé court du jour de la semaine (« lun. », « dim. »…) */
function weekdayLabel(iso: string): string {
  return new Date(iso + 'T12:00:00').toLocaleDateString('fr-FR', { weekday: 'short' })
}

/** Infobulle : valeur en kWh + date réelle de chaque série (les séries sont décalées) */
function ChartTooltip({ active, payload }: any) {
  if (!active || !payload?.length) return null
  const row = payload[0]?.payload as ChartRow
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-3 shadow-md dark:border-gray-700 dark:bg-gray-800">
      <p className="mb-2 text-xs font-semibold text-gray-900 dark:text-white">
        {row.day} {row.currentLabel}
      </p>
      <div className="space-y-1">
        {payload.map((entry: any) => (
          <div key={entry.dataKey} className="flex items-center justify-between gap-4 text-xs">
            <span className="flex items-center gap-1.5 text-gray-600 dark:text-gray-400">
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{ backgroundColor: entry.color }}
              />
              {entry.name}
            </span>
            <span className="font-medium text-gray-900 dark:text-white">
              {Number(entry.value).toFixed(1)} kWh · {row[`${entry.dataKey}Label` as keyof ChartRow]}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function TotalCard({
  label,
  value,
  hint,
  variation,
}: {
  label: string
  value: string
  hint: string
  variation?: number | null
}) {
  const isUp = (variation ?? 0) >= 0
  const variationColor = isUp
    ? 'text-emerald-600 dark:text-emerald-400'
    : 'text-red-600 dark:text-red-400'
  return (
    <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-4">
      <p className="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">{label}</p>
      <p className="text-2xl font-bold text-gray-900 dark:text-white">{value}</p>
      <div className="mt-1 flex items-center justify-between gap-2">
        <p className="text-xs text-gray-500 dark:text-gray-400">{hint}</p>
        {variation !== undefined && variation !== null && (
          <span className={`flex items-center gap-1 text-xs font-semibold ${variationColor}`}>
            {isUp ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
            {variation >= 0 ? '+' : ''}
            {variation.toFixed(1)}%
          </span>
        )}
      </div>
    </div>
  )
}

export function Last7DaysChart({ consumptionData }: Last7DaysChartProps) {
  const [mode, setMode] = useState<SevenDaysMode>('both')

  const model = useMemo(() => {
    const unit = getUnit(consumptionData) || 'Wh'
    const intervalLength = getIntervalLength(consumptionData) || 'P1D'

    // Dernière valeur conservée par jour : la mesure journalière n'a qu'un point par jour
    const byDate = new Map<string, number>()
    for (const reading of getReadings(consumptionData)) {
      const date = reading.date?.split('T')[0] || reading.date
      if (!date) continue
      byDate.set(
        date,
        readingEnergyWh({ ...reading, interval_length: reading.interval_length ?? intervalLength }, unit, intervalLength),
      )
    }
    if (byDate.size === 0) return null

    // Fenêtre des 7 derniers jours, jusqu'à hier (dernière donnée disponible)
    const now = new Date()
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 12, 0, 0, 0)
    const end = isoDate(yesterday)

    const dates: string[] = []
    for (let i = 6; i >= 0; i--) dates.push(addDays(end, -i))

    const sum = (values: number[]) => values.reduce((total, value) => total + value, 0)
    const pick = (shift: (iso: string) => string) => dates.map((date) => byDate.get(shift(date)) ?? 0)

    const current = pick((iso) => iso)
    const week = pick((iso) => addDays(iso, -7))
    const year = pick(yearMinusOne)

    const toKwh = (wh: number) => wh / 1000
    const totals = { current: toKwh(sum(current)), week: toKwh(sum(week)), year: toKwh(sum(year)) }
    const variation = (reference: number) => (reference > 0 ? ((totals.current - reference) / reference) * 100 : null)

    const chartData: ChartRow[] = dates.map((date, index) => ({
      key: date,
      day: weekdayLabel(date),
      current: toKwh(current[index]),
      currentLabel: frDate(date),
      week: toKwh(week[index]),
      weekLabel: frDate(addDays(date, -7)),
      year: toKwh(year[index]),
      yearLabel: frDate(yearMinusOne(date)),
    }))

    return {
      start: dates[0],
      end,
      chartData,
      totals,
      variations: { week: variation(totals.week), year: variation(totals.year) },
      available: { week: totals.week > 0, year: totals.year > 0 },
    }
  }, [consumptionData])

  const { available } = model ?? { available: { week: false, year: false } }

  // Une référence sans donnée (PDL récent, historique incomplet) n'est pas sélectionnable
  useEffect(() => {
    if (mode !== 'both' && !available[mode]) setMode('both')
  }, [mode, available])

  if (!model || model.totals.current <= 0) return null

  const showWeek = available.week && (mode === 'both' || mode === 'week')
  const showYear = available.year && (mode === 'both' || mode === 'year')
  const references: SevenDaysReference[] = [
    ...(showWeek ? (['week'] as const) : []),
    ...(showYear ? (['year'] as const) : []),
  ]
  const gridCols =
    references.length === 2
      ? 'md:grid-cols-3'
      : references.length === 1
        ? 'md:grid-cols-2'
        : 'md:grid-cols-1'

  const labels: Record<SevenDaysReference, string> = {
    week: 'Semaine précédente',
    year: 'Même période N-1',
  }
  const lineProps: Record<
    SevenDaysReference,
    { dataKey: SevenDaysReference; name: string; stroke: string; strokeDasharray: string }
  > = {
    week: { dataKey: 'week', name: labels.week, stroke: '#f59e0b', strokeDasharray: '6 4' },
    year: { dataKey: 'year', name: labels.year, stroke: '#94a3b8', strokeDasharray: '6 4' },
  }
  const hints: Record<SevenDaysReference, string> = {
    week: `${frDate(addDays(model.start, -7))} → ${frDate(addDays(model.end, -7))}`,
    year: `${frDate(yearMinusOne(model.start))} → ${frDate(yearMinusOne(model.end))}`,
  }

  const modeButtons: Array<{ value: SevenDaysMode; label: string; disabled?: boolean }> = [
    { value: 'week', label: 'Semaine dernière', disabled: !available.week },
    { value: 'year', label: 'N-1', disabled: !available.year },
    { value: 'both', label: 'Les deux', disabled: !available.week && !available.year },
  ]

  return (
    <section
      className="mt-6 rounded-xl shadow-md border bg-white dark:bg-gray-800 border-gray-300 dark:border-gray-700 overflow-hidden"
      data-testid="last-7-days-chart"
    >
      {/* En-tête avec sélecteur de références */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-6 border-b border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-700/50">
        <div className="flex items-center gap-2">
          <CalendarRange size={20} className="text-primary-600 dark:text-primary-400" />
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white">
            Comparatif des 7 derniers jours
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-gray-600 dark:text-gray-400 uppercase tracking-wider">
            {frDate(model.start)} → {frDate(model.end)}
          </span>
          {(available.week || available.year) && (
            <div
              className="flex items-center gap-1 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800"
              role="group"
              aria-label="Références à comparer"
            >
              {modeButtons.map((button) => (
                <button
                  key={button.value}
                  onClick={() => setMode(button.value)}
                  disabled={button.disabled}
                  aria-pressed={mode === button.value}
                  title={button.disabled ? 'Données non disponibles pour cette période' : undefined}
                  className={`px-3 py-1.5 text-xs font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 ${
                    mode === button.value
                      ? 'bg-primary-600 text-white'
                      : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700'
                  } ${button.disabled ? 'opacity-50 cursor-not-allowed' : ''}`}
                >
                  {button.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="px-6 pb-6 space-y-4 pt-4">
        {/* Totaux de la fenêtre et écart vs chaque référence */}
        <div className={`grid grid-cols-1 gap-4 ${gridCols}`}>
          <TotalCard
            label="7 derniers jours"
            value={`${model.totals.current.toFixed(1)} kWh`}
            hint={`${frDate(model.start)} → ${frDate(model.end)}`}
          />
          {showWeek && (
            <TotalCard
              label="Semaine précédente"
              value={`${model.totals.week.toFixed(1)} kWh`}
              hint={hints.week}
              variation={model.variations.week}
            />
          )}
          {showYear && (
            <TotalCard
              label="Même période N-1"
              value={`${model.totals.year.toFixed(1)} kWh`}
              hint={hints.year}
              variation={model.variations.year}
            />
          )}
        </div>

        {/* Courbe : chaque série alignée sur le jour de la semaine courant */}
        <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <div className="h-[320px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={model.chartData}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} className="dark:stroke-gray-700" />
                <XAxis
                  dataKey="day"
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
                  cursor={{ stroke: '#9ca3af', strokeDasharray: '3 3' }}
                  content={<ChartTooltip />}
                />
                <Legend verticalAlign="top" align="center" height={36} />
                <Line
                  type="monotone"
                  dataKey="current"
                  name="7 derniers jours"
                  stroke="#2563eb"
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                  activeDot={{ r: 5 }}
                />
                {showWeek && (
                  <Line {...lineProps.week} type="monotone" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
                )}
                {showYear && (
                  <Line {...lineProps.year} type="monotone" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
                )}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-3 text-xs text-gray-500 dark:text-gray-400 text-center">
            Axe : jour de la semaine de la période affichée. Chaque référence est replacée sur son propre
            jour&nbsp;: la semaine précédente décalée de 7 jours, N-1 décalée d'un an.
            <br />
            Bleu : 7 derniers jours
            {showWeek && ' • Ambre en pointillés : semaine précédente'}
            {showYear && ' • Gris en pointillés : même période N-1'}
          </p>
        </div>
      </div>
    </section>
  )
}
