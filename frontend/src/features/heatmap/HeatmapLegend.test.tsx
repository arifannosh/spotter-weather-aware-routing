import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { RISK_KEYS } from '../../types/trip'
import { RISK_STYLES } from '../risk/riskLevels'
import { HeatmapLegend } from './HeatmapLegend'
import { heatPoints, summarizeHeat, type HeatLayer, type HeatPoint } from './heatLayers'

const analysis = makeAnalysis()

function show(layer: HeatLayer = 'wind', points?: HeatPoint[], loadWeightLb = 35000) {
  const summary = summarizeHeat(points ?? heatPoints(analysis, layer))
  render(
    <HeatmapLegend
      layer={layer}
      scale={analysis.riskScales[layer]}
      summary={summary}
      loadWeightLb={loadWeightLb}
    />,
  )
}

const legend = (name: RegExp) => screen.getByRole('region', { name })

describe('HeatmapLegend', () => {
  it('names the layer and its unit', () => {
    show('rain')

    expect(legend(/Rain heatmap legend/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Rain (in/h)' })).toBeInTheDocument()
  })

  it('lists every risk level with the real weather range behind it', () => {
    show('wind')

    const items = within(legend(/Wind/)).getAllByRole('listitem')
    expect(items).toHaveLength(RISK_KEYS.length + 1)
    expect(items[0]).toHaveTextContent('Low: under 25 mph')
    expect(items[1]).toHaveTextContent('Moderate: 25 to 34 mph')
    expect(items[2]).toHaveTextContent('High: 35 to 44 mph')
    expect(items[3]).toHaveTextContent('Severe: 45 to 54 mph')
    expect(items[4]).toHaveTextContent('No Travel: 55 mph or more')
  })

  it('uses the ranges for the layer that is shown', () => {
    show('snow')

    expect(screen.getByText(/over 3.0 in\/h/)).toBeInTheDocument()
    expect(screen.queryByText(/55 mph or more/)).not.toBeInTheDocument()
  })

  it('counts the checkpoints at each level, so colour is never the only signal', () => {
    show('wind')

    const items = within(legend(/Wind/)).getAllByRole('listitem')
    expect(items[0]).toHaveTextContent('(8 checkpoints)')
    expect(items[1]).toHaveTextContent('(2 checkpoints)')
    expect(items[2]).toHaveTextContent('(1 checkpoint)')
    expect(items[3]).toHaveTextContent('(0 checkpoints)')
    expect(items[4]).toHaveTextContent('(1 checkpoint)')
    expect(items[5]).toHaveTextContent('No forecast: not available (0 checkpoints)')
  })

  it('uses the colours from the brief for the swatches', () => {
    show('wind')

    const swatches = within(legend(/Wind/))
      .getAllByRole('listitem')
      .map((item) => item.firstElementChild)
    RISK_KEYS.forEach((key, index) => {
      expect(swatches[index]).toHaveStyle({ backgroundColor: RISK_STYLES[key].background })
    })
  })

  describe('when there is no forecast', () => {
    const none = makeAnalysis('weather_unavailable')

    it('says plainly that the heatmap cannot be drawn', () => {
      show('wind', heatPoints(none, 'wind'))

      expect(screen.getByRole('note')).toHaveTextContent(
        'No wind forecast is available for any checkpoint at this time',
      )
      expect(screen.getByRole('note')).toHaveTextContent('cannot be drawn')
    })

    it('counts every checkpoint as having no forecast, none as Low', () => {
      show('wind', heatPoints(none, 'wind'))

      const items = within(legend(/Wind/)).getAllByRole('listitem')
      expect(items[0]).toHaveTextContent('(0 checkpoints)')
      expect(items[5]).toHaveTextContent('(12 checkpoints)')
    })
  })

  it('does not claim a missing forecast when only some is missing', () => {
    const points = heatPoints(analysis, 'wind')
    const [first, ...rest] = points
    if (!first) throw new Error('no points')

    show('wind', [{ ...first, level: null, value: null, unit: null }, ...rest])

    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    expect(within(legend(/Wind/)).getAllByRole('listitem')[5]).toHaveTextContent('(1 checkpoint)')
  })

  describe('load note', () => {
    it('is absent when the weather alone decides every level', () => {
      show('wind')

      expect(screen.queryByText(/because of the/)).not.toBeInTheDocument()
    })

    it('says how many checkpoints the load made worse', () => {
      const points = heatPoints(analysis, 'wind').map((p, i) => ({ ...p, raisedByLoad: i < 2 }))

      show('wind', points, 52000)

      expect(
        screen.getByText(/2 checkpoints rated higher than the weather alone gives/),
      ).toHaveTextContent('52,000 lb load')
    })
  })

  it('explains that circles are real checkpoint forecasts with nothing in between', () => {
    show('wind')

    expect(screen.getByText(/Nothing is estimated between checkpoints/)).toBeInTheDocument()
  })
})
