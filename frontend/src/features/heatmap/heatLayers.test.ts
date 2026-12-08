import { describe, expect, it } from 'vitest'
import { makeAnalysis, wireAnalysis } from '../../test/fixtures'
import { parseTripAnalysis } from '../../services/tripAnalysisService'
import { applyForecastStep } from '../forecast/forecastView'
import { makeTimeline } from '../../test/timelineFixtures'
import { heatPoints, summarizeHeat } from './heatLayers'

const analysis = makeAnalysis()

describe('heatPoints', () => {
  it('has one point for every checkpoint of every route, in route order', () => {
    const points = heatPoints(analysis, 'wind')

    expect(points).toHaveLength(12)
    expect(points.map((p) => p.id).slice(0, 5)).toEqual([
      'route-1-cp-1',
      'route-1-cp-2',
      'route-1-cp-3',
      'route-1-cp-4',
      'route-2-cp-1',
    ])
  })

  it('places each point exactly on its checkpoint', () => {
    const [first] = heatPoints(analysis, 'wind')
    const checkpoint = analysis.routes[0]?.checkpoints[0]

    expect(first).toMatchObject({
      latitude: checkpoint?.latitude,
      longitude: checkpoint?.longitude,
    })
  })

  it('reads the real value and level of the chosen layer', () => {
    const wind = heatPoints(analysis, 'wind')[2] // route 1, checkpoint 3: No Travel
    const rain = heatPoints(analysis, 'rain')[2]

    expect(wind).toMatchObject({ value: 62, unit: 'mph', level: { key: 'no_travel' } })
    expect(rain).toMatchObject({ value: 0.02, unit: 'in/h', level: { key: 'low' } })
  })

  it('gives each layer its own level for the same checkpoint', () => {
    const levels = (layer: 'wind' | 'rain' | 'snow') =>
      heatPoints(analysis, layer).map((p) => p.level?.key)

    expect(levels('wind')[1]).toBe('moderate')
    expect(levels('rain')[1]).toBe('low')
    expect(levels('snow')[1]).toBe('low')
  })

  it('sizes a circle as half the stretch the checkpoint stands for', () => {
    const middle = heatPoints(analysis, 'wind')[1] // represents 12.5 to 37.5 mi: a 25 mi stretch
    const first = heatPoints(analysis, 'wind')[0] // represents 0 to 37.5 mi

    expect(middle?.radiusMeters).toBeCloseTo(12.5 * 1609.344, 3)
    expect(first?.radiusMeters).toBeCloseTo(18.75 * 1609.344, 3)
  })

  it('never draws a circle too small to see', () => {
    const wire = wireAnalysis()
    const checkpoint = wire.routes[0]?.checkpoints[1]
    if (checkpoint) {
      checkpoint.risk.represented_from_miles = 50
      checkpoint.risk.represented_to_miles = 50.1
    }

    const point = heatPoints(parseTripAnalysis(wire), 'wind')[1]

    expect(point?.radiusMeters).toBe(2000)
  })

  it('falls back to the checkpoint interval when the stretch is not known', () => {
    const wire = wireAnalysis()
    const checkpoint = wire.routes[0]?.checkpoints[1]
    if (checkpoint) {
      checkpoint.risk.represented_from_miles = null as never
      checkpoint.risk.represented_to_miles = null as never
    }

    const point = heatPoints(parseTripAnalysis(wire), 'wind')[1]

    expect(point?.radiusMeters).toBeCloseTo((25 / 2) * 1609.344, 3)
  })

  it('has no level, value or unit where there is no forecast, never Low', () => {
    const none = makeAnalysis('weather_unavailable')

    for (const layer of ['wind', 'rain', 'snow'] as const) {
      for (const point of heatPoints(none, layer)) {
        expect(point).toMatchObject({ level: null, value: null, unit: null, raisedByLoad: false })
      }
    }
  })

  it('flags a checkpoint that the load made worse than the weather alone', () => {
    const wire = wireAnalysis()
    const hazard = wire.routes[1]?.checkpoints[0]?.risk.hazards[0]
    if (hazard) {
      hazard.weather_level = { key: 'high', label: 'High', score: 3 }
      hazard.level = { key: 'severe', label: 'Severe', score: 4 }
    }

    const points = heatPoints(parseTripAnalysis(wire), 'wind')

    expect(points.filter((p) => p.raisedByLoad).map((p) => p.id)).toEqual(['route-2-cp-1'])
    expect(points[4]?.level?.key).toBe('severe')
  })

  it('follows the departure hour when it is given a shifted trip', () => {
    const shifted = applyForecastStep(analysis, makeTimeline().steps[30] ?? fail('no step'))

    const levels = heatPoints(shifted, 'wind').map((p) => p.level?.key)

    expect(levels.filter((key) => key === 'no_travel')).toHaveLength(3)
  })
})

describe('summarizeHeat', () => {
  it('counts the checkpoints at each level', () => {
    const summary = summarizeHeat(heatPoints(analysis, 'wind'))

    expect(summary).toEqual({
      total: 12,
      counts: { low: 8, moderate: 2, high: 1, severe: 0, no_travel: 1 },
      unavailable: 0,
      raisedByLoad: 0,
    })
  })

  it('counts checkpoints without a forecast separately from every level', () => {
    const summary = summarizeHeat(heatPoints(makeAnalysis('weather_unavailable'), 'rain'))

    expect(summary.total).toBe(12)
    expect(summary.unavailable).toBe(12)
    expect(Object.values(summary.counts).every((count) => count === 0)).toBe(true)
  })

  it('adds up to the number of points', () => {
    const summary = summarizeHeat(heatPoints(analysis, 'snow'))

    const counted = Object.values(summary.counts).reduce((a, b) => a + b, 0)
    expect(counted + summary.unavailable).toBe(summary.total)
  })

  it('handles no points', () => {
    expect(summarizeHeat([])).toMatchObject({ total: 0, unavailable: 0, raisedByLoad: 0 })
  })
})

function fail(message: string): never {
  throw new Error(message)
}
