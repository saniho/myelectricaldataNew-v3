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
import { PeriodSelector } from '@/components/PeriodSelector'
import { getIntervalLength, getReadings, getUnit, readingEnergyWh } from '@/utils/enedisMeasure'

/**
 * Comparatif sur une fenêtre de dates choisie (7 jours par défaut, 92 jours au maximum)
 * avec deux références alignées jour par jour :
 *  - la période précédente de même durée (« semaine précédente » pour une fenêtre de 7 jours) ;
 *  - la même période l'année précédente (N-1).
 *
 * La fenêtre est bornée par la donnée la plus ancienne en cache et par hier (J-1) : la sélection
 * se fait avec PeriodSelector, qui grise les jours sans donnée. Un jour sans donnée interrompt la
 * courbe (null) au lieu d'afficher un 0 kWh qui n'existe pas.
 *
 * Aucun appel API supplémentaire : tout est calculé depuis la mesure journalière déjà en cache.
 */

/** Références comparables à la fenêtre affichée */
export type SevenDaysReference = 'previous' | 'year'

/** Sélecteur de références affichées dans la courbe */
export type SevenDaysMode = SevenDaysReference | 'both'

interface Last7DaysChartProps {
  consumptionData: any // EnedisMeasure journalière
}

interface DateRange {
  start: string
  end: string
}

interface ChartRow {
  key: string
  /** Libellé de l'axe X : jour de la semaine (fenêtre courte) ou date (fenêtre longue) */
  label: string
  /** Titre de l'infobulle : date complète de la fenêtre courante */
  title: string
  current: number | null
  currentLabel: string
  previous?: number | null
  previousLabel?: string
  year?: number | null
  yearLabel?: string
}

/** Fenêtre maximale : au-delà, trois courbes de 90+ points ne se lisent plus */
const MAX_DAYS = 92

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

/** Date au format français JJ/MM/AAAA */
function frDateLong(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day}/${month}/${year}`
}

/** Décale une date ISO de `days` jours (calcul en local à midi, jamais en UTC) */
function addDays(iso: string, days: number): string {
  const date = new Date(iso + 'T12:00:00')
  date.setDate(date.getDate() + days)
  return isoDate(date)
}

/** Nombre de jours de `from` à `inclus` (0 si même jour) */
function spanDays(from: string, to: string): number {
  const [y1, m1, d1] = from.split('-').map(Number)
  const [y2, m2, d2] = to.split('-').map(Number)
  return Math.round((Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / 86400000) + 1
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

/** Hier à midi : dernière journée disponible (J-1) */
function yesterdayIso(): string {
  const now = new Date()
  return isoDate(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 12, 0, 0, 0))
}

/** Fenêtre glissante de `days` jours se terminant hier */
function lastDaysRange(days: number): DateRange {
  const end = yesterdayIso()
  return { start: addDays(end, -(days - 1)), end }
}

/** Infobulle : valeur en kWh + date réelle de chaque série (les séries sont décalées) */
function ChartTooltip({ active, payload }: any) {
  if (!active || !payload?.length) return null
  const row = payload[0]?.payload as ChartRow
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-3 shadow-md dark:border-gray-700 dark:bg-gray-800">
      <p className="mb-2 text-xs font-semibold text-gray-900 dark:text-white">{row.title}</p>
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
              {entry.value === null || entry.value === undefined
                ? '—'
                : `${Number(entry.value).toFixed(1)} kWh · ${row[`${entry.dataKey}Label` as keyof ChartRow]}`}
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
  // Fenêtre affichée : 7 derniers jours par défaut, modifiable via PeriodSelector
  const [range, setRange] = useState<DateRange>(() => lastDaysRange(7))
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

    // NB : Object.keys() sur un Map renvoie [] — on déplie les clés du Map
    const dates = [...byDate.keys()].sort()
    const minDate = dates[0]

    // Bornes de la fenêtre : de la donnée la plus ancienne à hier (J-1)
    const yesterday = yesterdayIso()
    const end = range.end > yesterday ? yesterday : range.end
    const start = range.start < minDate ? minDate : range.start
    const lastDay = addDays(end, -1)
    const from = start > end ? lastDay : start

    const windowDates: string[] = []
    for (let iso = from; iso <= end; iso = addDays(iso, 1)) windowDates.push(iso)
    const span = windowDates.length
    const toKwh = (wh: number) => wh / 1000

    // null = jour sans donnée : la courbe s'interrompt au lieu de tomber à 0 kWh
    const valueAt = (iso: string): number | null => {
      const value = byDate.get(iso)
      return value === undefined ? null : toKwh(value)
    }
    // Période précédente de même durée : la fenêtre reculée de sa propre longueur
    const previousDates = windowDates.map((iso) => addDays(iso, -span))

    const current = windowDates.map(valueAt)
    const previous = previousDates.map(valueAt)
    const year = windowDates.map(yearMinusOne).map(valueAt)

    const total = (values: Array<number | null>) =>
      values.reduce<number>((sum, value) => sum + (value ?? 0), 0)
    const covered = (values: Array<number | null>) => values.filter((value) => value !== null).length

    const totals = { current: total(current), previous: total(previous), year: total(year) }
    const variation = (reference: number) =>
      reference > 0 ? ((totals.current - reference) / reference) * 100 : null

    const showDates = span > 10
    const chartData: ChartRow[] = windowDates.map((date, index) => ({
      key: date,
      label: showDates ? frDate(date) : weekdayLabel(date),
      title: showDates ? frDateLong(date) : `${weekdayLabel(date)} ${frDateLong(date)}`,
      current: current[index],
      currentLabel: frDate(date),
      previous: previous[index],
      previousLabel: frDate(previousDates[index]),
      year: year[index],
      yearLabel: frDate(yearMinusOne(date)),
    }))

    return {
      start: from,
      end,
      span,
      minDate,
      availableDates: new Set(dates),
      daysWithData: covered(current),
      chartData,
      totals,
      variations: { previous: variation(totals.previous), year: variation(totals.year) },
      available: { previous: totals.previous > 0, year: totals.year > 0 },
    }
  }, [consumptionData, range])

  // Identité stable : sinon l'effet ci-dessous se rejoue à chaque rendu
  const available = useMemo(() => model?.available ?? { previous: false, year: false }, [model])

  // Une référence sans donnée (PDL récent, historique incomplet) n'est pas sélectionnable
  useEffect(() => {
    if (mode !== 'both' && !available[mode]) setMode('both')
  }, [mode, available])

  const yesterday = yesterdayIso()
  const isDefaultRange = range.start === lastDaysRange(7).start && range.end === yesterday

  // Sans donnée sur la fenêtre par défaut, le bloc reste masqué (rien à afficher au chargement).
  // Sur une fenêtre choisie, il reste visible avec un état vide : sinon le sélecteur disparaît
  // avec lui et l'utilisateur ne peut plus revenir en arrière.
  if (!model) return null
  if (model.totals.current <= 0 && isDefaultRange) return null

  const span = model.span
  const isEmpty = model.totals.current <= 0

  // « Semaine précédente » n'a de sens que sur 7 jours : au-delà on parle de période
  const previousName = span === 7 ? 'Semaine précédente' : 'Période précédente'
  const previousButton = span === 7 ? 'Semaine dernière' : 'Période précédente'
  const previousStart = addDays(model.start, -span)
  const previousEnd = addDays(model.start, -1)

  const showPrevious = available.previous && (mode === 'both' || mode === 'previous')
  const showYear = available.year && (mode === 'both' || mode === 'year')
  const references: SevenDaysReference[] = [
    ...(showPrevious ? (['previous'] as const) : []),
    ...(showYear ? (['year'] as const) : []),
  ]
  const gridCols =
    references.length === 2
      ? 'md:grid-cols-3'
      : references.length === 1
        ? 'md:grid-cols-2'
        : 'md:grid-cols-1'

  const labels: Record<SevenDaysReference, string> = {
    previous: previousName,
    year: 'Même période N-1',
  }
  const lineProps: Record<
    SevenDaysReference,
    { dataKey: SevenDaysReference; name: string; stroke: string; strokeDasharray: string }
  > = {
    previous: { dataKey: 'previous', name: previousName, stroke: '#f59e0b', strokeDasharray: '6 4' },
    year: { dataKey: 'year', name: labels.year, stroke: '#94a3b8', strokeDasharray: '6 4' },
  }
  const hints: Record<SevenDaysReference, string> = {
    previous: `${frDate(previousStart)} → ${frDate(previousEnd)}`,
    year: `${frDate(yearMinusOne(model.start))} → ${frDate(yearMinusOne(model.end))}`,
  }

  const modeButtons: Array<{ value: SevenDaysMode; label: string; disabled?: boolean }> = [
    { value: 'previous', label: previousButton, disabled: !available.previous },
    { value: 'year', label: 'N-1', disabled: !available.year },
    { value: 'both', label: 'Les deux', disabled: !available.previous && !available.year },
  ]

  // Raccourcis : navigation par période + fenêtres glissantes terminées hier
  const shiftRange = (direction: 1 | -1) => {
    const shift = direction * span
    let start = addDays(model.start, shift)
    let end = addDays(model.end, shift)
    if (end > yesterday) {
      end = yesterday
      start = addDays(end, -(span - 1))
    }
    if (start < model.minDate) {
      start = model.minDate
      end = addDays(start, span - 1)
      if (end > yesterday) end = yesterday
    }
    setRange({ start, end })
  }

  const isLastDays = (days: number) =>
    range.start === lastDaysRange(days).start && range.end === lastDaysRange(days).end

  // Semaine calendaire en cours (lundi → dimanche), bornée aux données et à hier
  const currentWeekRange = (): DateRange => {
    const now = new Date()
    const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7), 12, 0, 0, 0)
    const start = isoDate(monday) < model.minDate ? model.minDate : isoDate(monday)
    const sunday = addDays(isoDate(monday), 6)
    return { start, end: sunday > yesterday ? yesterday : sunday }
  }
  const weekRange = currentWeekRange()
  const isCurrentWeek = range.start === weekRange.start && range.end === weekRange.end

  // Bornage de la sélection : 92 jours au maximum, dans la plage [donnée la plus ancienne ; hier]
  const handleRangeChange = (start: string, end: string) => {
    // On repère d'abord l'extrémité que l'utilisateur a bougée, avant tout bornage
    const touchedStart = start !== range.start
    let from = start
    let to = end
    if (from < model.minDate) from = model.minDate
    if (to > yesterday) to = yesterday
    if (spanDays(from, to) < 1) return
    if (spanDays(from, to) > MAX_DAYS) {
      if (touchedStart) {
        // il a repoussé le début : on garde le début, on raccourcit par la fin
        to = addDays(from, MAX_DAYS - 1)
        if (to > yesterday) {
          to = yesterday
          from = addDays(to, -(MAX_DAYS - 1))
          if (from < model.minDate) from = model.minDate
        }
      } else {
        // il a avancé la fin : on garde la fin, on raccourcit par le début
        from = addDays(to, -(MAX_DAYS - 1))
        if (from < model.minDate) from = model.minDate
      }
    }
    setRange({ start: from, end: to })
  }

  const shortcuts = [
    {
      label: '◀',
      onClick: () => shiftRange(-1),
      disabled: model.start <= model.minDate,
      tooltip: 'Période précédente',
    },
    { label: '7 jours', onClick: () => setRange(lastDaysRange(7)), active: isLastDays(7) },
    { label: '14 jours', onClick: () => setRange(lastDaysRange(14)), active: isLastDays(14) },
    { label: '30 jours', onClick: () => setRange(lastDaysRange(30)), active: isLastDays(30) },
    { label: 'Semaine en cours', onClick: () => setRange(currentWeekRange()), active: isCurrentWeek },
    {
      label: '▶',
      onClick: () => shiftRange(1),
      disabled: model.end >= yesterday,
      tooltip: 'Période suivante',
    },
  ]

  const missingDays = model.span - model.daysWithData
  const tickInterval = span <= 10 ? 0 : Math.ceil(span / 7)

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
            {model.end === yesterday
              ? `Comparatif des ${span} derniers jours`
              : 'Comparatif de période'}
          </h2>
          <span className="text-xs font-medium text-gray-600 dark:text-gray-400 uppercase tracking-wider">
            {frDate(model.start)} → {frDate(model.end)}
          </span>
        </div>
        {(available.previous || available.year) && (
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

      <div className="px-6 pb-6 space-y-4 pt-4">
        {/* Sélection de la période : début → fin, raccourcis, jours sans donnée grisés */}
        <PeriodSelector
          startDate={model.start}
          endDate={model.end}
          onRangeChange={handleRangeChange}
          minDate={model.minDate}
          availableDates={model.availableDates}
          shortcuts={shortcuts}
        />

        {isEmpty ? (
          <div className="rounded-lg border border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/20 p-6 text-center">
            <p className="text-sm font-medium text-amber-800 dark:text-amber-200">
              Aucune donnée de consommation sur cette période
            </p>
            <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">
              Choisissez une autre fenêtre avec les raccourcis ci-dessus ou dans le calendrier.
            </p>
          </div>
        ) : (
          <>
            {/* Totaux de la fenêtre et écart vs chaque référence */}
            <div className={`grid grid-cols-1 gap-4 ${gridCols}`}>
              <TotalCard
                label={`${span} jour${span > 1 ? 's' : ''}`}
                value={`${model.totals.current.toFixed(1)} kWh`}
                hint={`${frDate(model.start)} → ${frDate(model.end)}`}
              />
              {showPrevious && (
                <TotalCard
                  label={previousName}
                  value={`${model.totals.previous.toFixed(1)} kWh`}
                  hint={hints.previous}
                  variation={model.variations.previous}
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

            {/* Jours sans donnée : la courbe est interrompue, les totaux ne comptent que les jours réels */}
            {missingDays > 0 && (
              <p className="text-xs text-amber-600 dark:text-amber-400">
                ⚠️ {missingDays} jour{missingDays > 1 ? 's' : ''} sans donnée sur {span} — la courbe est
                interrompue sur {missingDays > 1 ? 'ces jours' : 'ce jour'}.
              </p>
            )}

            {/* Courbe : chaque série alignée sur le jour de la fenêtre courant */}
            <div className="rounded-lg border border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
              <div className="h-[320px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={model.chartData}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} className="dark:stroke-gray-700" />
                    <XAxis
                      dataKey="label"
                      tick={{ fontSize: 11, fill: '#6b7280' }}
                      axisLine={false}
                      tickLine={false}
                      interval={tickInterval}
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
                      name={`${span} jour${span > 1 ? 's' : ''} affiché${span > 1 ? 's' : ''}`}
                      stroke="#2563eb"
                      strokeWidth={2.5}
                      dot={{ r: 3 }}
                      activeDot={{ r: 5 }}
                      connectNulls={false}
                    />
                    {showPrevious && (
                      <Line
                        {...lineProps.previous}
                        type="monotone"
                        strokeWidth={2}
                        dot={{ r: 3 }}
                        activeDot={{ r: 5 }}
                        connectNulls={false}
                      />
                    )}
                    {showYear && (
                      <Line
                        {...lineProps.year}
                        type="monotone"
                        strokeWidth={2}
                        dot={{ r: 3 }}
                        activeDot={{ r: 5 }}
                        connectNulls={false}
                      />
                    )}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-3 text-xs text-gray-500 dark:text-gray-400 text-center">
                Axe : {span <= 10 ? 'jour de la semaine' : 'date'} de la période affichée. Chaque
                référence est replacée sur son propre jour&nbsp;: la période précédente décalée de{' '}
                {span} jour{span > 1 ? 's' : ''}, N-1 décalée d'un an.
                <br />
                Bleu : période affichée
                {showPrevious && ` • Ambre en pointillés : ${previousName.toLowerCase()}`}
                {showYear && ' • Gris en pointillés : même période N-1'}
              </p>
            </div>
          </>
        )}
      </div>
    </section>
  )
}
