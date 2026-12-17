import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Last7DaysChart } from '../Last7DaysChart'
import { buildMeasure } from '@/utils/enedisMeasure'

// recharts ne dessine rien sous jsdom : on capte les données et les séries que le composant lui confie
const chart = vi.hoisted(() => ({
  data: [] as Array<Record<string, any>>,
  lines: [] as Array<{ dataKey: string; name: string; type?: string }>,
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

/** Fenêtre de 7 jours se terminant `offset` jours avant hier, à `wh` Wh par jour */
const windowDays = (offset: number, wh: number) =>
  Array.from({ length: 7 }, (_, index) => ({
    date: iso(shiftDays(offset - 6 + index)),
    value: wh,
  }))

/** Même fenêtre que les 7 derniers jours, mais il y a un an */
const windowYearAgo = (wh: number) =>
  Array.from({ length: 7 }, (_, index) => ({
    date: iso(shiftYear(-6 + index)),
    value: wh,
  }))

const measure = (...series: Array<Array<{ date: string; value: number }>>) =>
  buildMeasure(series.flat(), { grandeurMetier: 'CONS', unite: 'Wh', pas: 'P1D' })

// 7 derniers jours : 2 kWh/jour (14 kWh), semaine précédente : 1 kWh/jour (7 kWh),
// même période N-1 : 3 kWh/jour (21 kWh)
const fullMeasure = () => measure(windowDays(0, 2000), windowDays(-7, 1000), windowYearAgo(3000))

describe('Last7DaysChart : comparatif des 7 derniers jours', () => {
  beforeEach(() => {
    chart.data = []
    chart.lines = []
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

    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'week', 'year'])
    // Aucune série en histogramme : le comparatif est tracé en courbe
    expect(chart.lines.every((line) => line.type === 'monotone')).toBe(true)

    const start = iso(shiftDays(-6))
    expect(chart.data).toHaveLength(7)
    expect(chart.data[0].currentLabel).toBe(`${start.slice(8, 10)}/${start.slice(5, 7)}`)
    // La semaine précédente est décalée de 7 jours, N-1 d'un an
    expect(chart.data[0].week).toBe(1)
    expect(chart.data[0].year).toBe(3)
    expect(chart.data[0].current).toBe(2)
  })

  it('retire la série de la référence non sélectionnée', () => {
    render(<Last7DaysChart consumptionData={fullMeasure()} />)

    fireEvent.click(screen.getByRole('button', { name: 'Semaine dernière' }))
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'week'])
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
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current', 'week'])
    expect(screen.queryByText('21.0 kWh')).not.toBeInTheDocument()
  })

  it("ne s'affiche pas si la fenêtre courante est vide malgré un historique plus ancien", () => {
    const { container } = render(
      <Last7DaysChart consumptionData={measure(windowDays(-7, 1000), windowYearAgo(3000))} />,
    )
    expect(container.firstChild).toBeNull()
  })

  it("masque le sélecteur quand aucune référence n'est disponible", () => {
    render(<Last7DaysChart consumptionData={measure(windowDays(0, 2000))} />)

    expect(screen.queryByRole('group', { name: 'Références à comparer' })).not.toBeInTheDocument()
    expect(screen.getByText('14.0 kWh')).toBeInTheDocument()
    expect(chart.lines.map((line) => line.dataKey)).toEqual(['current'])
  })
})
