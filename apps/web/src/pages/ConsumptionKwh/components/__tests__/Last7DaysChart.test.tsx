import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { Last7DaysChart } from '../Last7DaysChart'
import { buildMeasure } from '@/utils/enedisMeasure'

// recharts ne dessine rien sous jsdom : on capte les données et les séries que le composant lui confie
const chart = vi.hoisted(() => ({
  data: [] as Array<Record<string, any>>,
  lines: [] as Array<{ dataKey: string; name: string; type?: string }>,
}))

// Le sélecteur de période (DayPicker) est remplacé par ses raccourcis et la fenêtre courante,
// afin de piloter la fenêtre sans ouvrir un calendrier sous jsdom
const period = vi.hoisted(() => ({
  range: '',
  change: null as null | ((start: string, end: string) => void),
}))

vi.mock('recharts', () => {
  const Nothing = () => null
  return {
    ResponsiveContainer: ({ children }: any) => <div>{children}</div>,
    LineChart: ({ data, children }: any) => {
      chart.data = data
      chart.lines = []
      return <div>{children}</div>
    },
    Line: ({ dataKey, name, type }: any) => {
      chart.lines.push({ dataKey, name, type })
      return null
    },
    XAxis: Nothing,
    YAxis: Nothing,
    CartesianGrid: Nothing,
    Tooltip: Nothing,
    Legend: Nothing,
  }
})

vi.mock('@/components/PeriodSelector', () => ({
  PeriodSelector: ({
    startDate,
    endDate,
    onRangeChange,
    shortcuts,
  }: {
    startDate: string
    endDate: string
    onRangeChange: (start: string, end: string) => void
    shortcuts?: Array<{ label: string; onClick: () => void; disabled?: boolean; tooltip?: string }>
  }) => {
    period.range = `${startDate} → ${endDate}`
    period.change = onRangeChange
    return (
      <div data-testid="period-selector">
        <span data-testid="period-range">{period.range}</span>
        {shortcuts?.map((shortcut) => (
          <button
            key={shortcut.label}
            onClick={shortcut.onClick}
            disabled={shortcut.disabled}
            title={shortcut.tooltip}
          >
            {shortcut.label}
          </button>
        ))}
      </div>
    )
  },
}))

/** Date locale au format YYYY-MM-DD */
const iso = (date: Date) =>
  date.getFullYear() +
  '-' +
  String(date.getMonth() + 1).padStart(2, '0') +
  '-' +
  String(date.getDate()).padStart(2, '0')

// Hier à midi : dernière journée disponible, comme le composant
const now = new Date()
const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 12, 0, 0, 0)

const shiftDays = (days: number) =>
  new Date(yesterday.getFullYear(), yesterday.getMonth(), yesterday.getDate() + days, 12, 0, 0, 0)

/** Même date il y a un an (29/02 ramené au 28/02 comme le composant) */
const shiftYear = (days: number) => {
  const date = shiftDays(days)
  const maxDay = new Date(date.getFullYear() - 1, date.getMonth() + 1, 0).getDate()
  return new Date(
    date.getFullYear() - 1,
    date.getMonth(),
    Math.min(date.getDate(), maxDay),
    12, 0, 0, 0,
  )
}

/** Fenêtre de `count` jours se terminant `endOffset` jours avant hier, à `wh` Wh par jour */
const rangeDays = (endOffset: number, count: number, wh: number) =>
  Array.from({ length: count }, (_, index) => ({
    date: iso(shiftDays(endOffset - count + 1 + index)),
    value: wh,
  }))

/** Fenêtre de 7 jours se terminant `offset` jours avant hier, à `wh` Wh par jour */
const windowDays = (offset: number, wh: number) => rangeDays(offset, 7, wh)

/** Même fenêtre que les `count` derniers jours, mais il y a un an */
const rangeYearAgo = (count: number, wh: number) =>
  Array.from({ length: count }, (_, index) => ({
    date: iso(shiftYear(-count + 1 + index)),
    value: wh,
  }))

const measure = (...series: Array<Array<{ date: string; value: number }>>) =>
  buildMeasure(series.flat(), { grandeurMetier: 'CONS', unite: 'Wh', pas: 'P1D' })

// 7 derniers jours : 2 kWh/jour (14 kWh), semaine précédente : 1 kWh/jour (7 kWh),
// même période N-1 : 3 kWh/jour (21 kWh)
const fullMeasure = () => measure(windowDays(0, 2000), windowDays(-7, 1000), rangeYearAgo(7, 3000))

describe('Last7DaysChart : comparatif des 7 derniers jours', () => {
  beforeEach(() => {
    chart.data = []
    chart.lines = []
    period.range = ''
    period.change = null
  })

  it("ne s'affiche pas sans donnée de consommation", () => {
    const { container } = render(<Last7DaysChart consumptionData={null} />)
    expect(container.firstChild).toBeNull()
  })

  it('affiche les totaux des trois séries et les écarts calculés', () => {
    render(<Last7DaysChart consumptionData={fullMeasure()} />)

    expect(screen.getByText('14.0 kWh')).toBeInTheDocument()
    expect(screen.getByText('7.0 kWh')).toBeInTheDocument()
    expect(screen.getByText('21.0 kWh')).toBeInTheDocument()
    // 14 vs 7 = +100 %, 14 vs 21 = -33,3 %
    expect(screen.getByText('+100.0%')).toBeInTheDocument()
    expect(screen.getByText('-33.3%')).toBeInTheDocument()
  })

  it('dessine trois courbes superposées par défaut, alignées sur le jour de la semaine', () => {
    render(<Last7DaysChart consumptionData={fullMeasure()} />)

    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'previous', 'year'])
    // Aucune série en histogramme : le comparatif est tracé en courbe
    expect(chart.lines.every((line) => line.type === 'monotone')).toBe(true)

    const start = iso(shiftDays(-6))
    expect(chart.data).toHaveLength(7)
    expect(chart.data[0].currentLabel).toBe(`${start.slice(8, 10)}/${start.slice(5, 7)}`)
    // La période précédente est décalée de la durée de la fenêtre (7 jours ici), N-1 d'un an
    expect(chart.data[0].previous).toBe(1)
    expect(chart.data[0].year).toBe(3)
    expect(chart.data[0].current).toBe(2)
  })

  it('retire la série de la référence non sélectionnée', () => {
    render(<Last7DaysChart consumptionData={fullMeasure()} />)

    fireEvent.click(screen.getByRole('button', { name: 'Semaine dernière' }))
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'previous'])
    expect(screen.getByText('7.0 kWh')).toBeInTheDocument()
    expect(screen.queryByText('21.0 kWh')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'N-1' }))
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'year'])
    expect(screen.getByText('21.0 kWh')).toBeInTheDocument()
    expect(screen.queryByText('7.0 kWh')).not.toBeInTheDocument()
  })

  it('désactive une référence sans donnée (PDL sans historique N-1)', () => {
    render(<Last7DaysChart consumptionData={measure(windowDays(0, 2000), windowDays(-7, 1000))} />)

    const yearButton = screen.getByRole('button', { name: 'N-1' })
    expect(yearButton).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Semaine dernière' })).toBeEnabled()
    // La série absente n'est jamais tracée
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'previous'])
    expect(screen.queryByText('21.0 kWh')).not.toBeInTheDocument()
  })

  it("ne s'affiche pas si la fenêtre courante est vide malgré un historique plus ancien", () => {
    const { container } = render(
      <Last7DaysChart consumptionData={measure(windowDays(-7, 1000), rangeYearAgo(7, 3000))} />,
    )
    expect(container.firstChild).toBeNull()
  })

  it("masque le sélecteur quand aucune référence n'est disponible", () => {
    render(<Last7DaysChart consumptionData={measure(windowDays(0, 2000))} />)

    expect(screen.queryByRole('group', { name: 'Références à comparer' })).not.toBeInTheDocument()
    expect(screen.getByText('14.0 kWh')).toBeInTheDocument()
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current'])
  })

  it('change la fenêtre avec un raccourci et recalcule la période précédente de même durée', () => {
    render(
      <Last7DaysChart
        consumptionData={measure(
          rangeDays(0, 14, 2000),
          rangeDays(-14, 14, 1000),
          rangeYearAgo(14, 3000),
        )}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '14 jours' }))

    expect(screen.getByTestId('period-range')).toHaveTextContent(
      `${iso(shiftDays(-13))} → ${iso(shiftDays(0))}`,
    )
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'previous', 'year'])
    expect(screen.getByText('28.0 kWh')).toBeInTheDocument()
    // La période précédente décale de la durée choisie (14 jours), plus de « semaine »
    expect(screen.getByText('14.0 kWh')).toBeInTheDocument()
    expect(screen.getByText('42.0 kWh')).toBeInTheDocument()
    expect(screen.getAllByText('Période précédente').length).toBeGreaterThan(0)
  })

  it('décale la fenêtre avec « ◀ » jusqu’à la donnée la plus ancienne', () => {
    render(
      <Last7DaysChart
        consumptionData={measure(windowDays(0, 2000), windowDays(-7, 1000), windowDays(-14, 500))}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '◀' }))
    expect(screen.getByTestId('period-range')).toHaveTextContent(
      `${iso(shiftDays(-13))} → ${iso(shiftDays(-7))}`,
    )
    // Fenêtre déplacée sur la semaine précédente : 1 kWh/jour
    expect(screen.getByText('7.0 kWh')).toBeInTheDocument()

    // Encore un décalage : on atteint la donnée la plus ancienne, la navigation arrière s'éteint
    fireEvent.click(screen.getByRole('button', { name: '◀' }))
    expect(screen.getByTestId('period-range')).toHaveTextContent(
      `${iso(shiftDays(-20))} → ${iso(shiftDays(-14))}`,
    )
    expect(screen.getByRole('button', { name: '◀' })).toBeDisabled()
  })

  it('interrompt la courbe sur un jour sans donnée au lieu d’afficher 0 kWh', () => {
    const withHole = rangeDays(0, 7, 2000).filter((_, index) => index !== 3)
    render(<Last7DaysChart consumptionData={measure(withHole, windowDays(-7, 1000))} />)

    // Le trou est un trou : null (courbe interrompue), pas 0
    expect(chart.data[3].current).toBeNull()
    expect(screen.getByText(/1 jour sans donnée sur 7/)).toBeInTheDocument()
    // Le total ne compte que les 6 jours réels
    expect(screen.getByText('12.0 kWh')).toBeInTheDocument()
  })

  it('borne la fenêtre libre à 92 jours et aux données disponibles', () => {
    // 150 jours de données se terminant hier
    render(<Last7DaysChart consumptionData={measure(rangeDays(0, 150, 1000))} />)

    const minDate = iso(shiftDays(-149))
    // Sélection démesurée dans le passé : bornée à la donnée la plus ancienne, sur 92 jours
    act(() => period.change?.('2020-01-01', iso(shiftDays(10))))
    expect(screen.getByTestId('period-range')).toHaveTextContent(
      `${minDate} → ${iso(shiftDays(-149 + 91))}`,
    )

    // Fin poussée au-delà de hier : ramenée à hier, le début suit à 92 jours en arrière
    act(() => period.change?.(iso(shiftDays(-149)), iso(shiftDays(10))))
    expect(screen.getByTestId('period-range')).toHaveTextContent(
      `${iso(shiftDays(-91))} → ${iso(shiftDays(0))}`,
    )
  })
})
