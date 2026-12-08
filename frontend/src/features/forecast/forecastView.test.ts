import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { makeTimeline } from '../../test/timelineFixtures'
import { addHours, applyForecastStep } from './forecastView'

const analysis = makeAnalysis()
const timeline = makeTimeline()
const step = (hours: number) => {
  const found = timeline.steps[hours]
  if (!found) throw new Error(`no step ${hours}`)
  return found
}

describe('addHours', () => {
  it('moves an instant later by whole hours', () => {
    expect(addHours('2026-12-08T15:00:00Z', 6)).toBe('2026-12-08T21:00:00.000Z')
  })

  it('crosses midnight and month ends', () => {
    expect(addHours('2026-12-31T22:30:00Z', 3)).toBe('2027-01-01T01:30:00.000Z')
  })
})

describe('applyForecastStep', () => {
  it('moves the departure by the offset and keeps what was asked for', () => {
    const shifted = applyForecastStep(analysis, step(6))

    expect(shifted.departureTime).toBe('2026-12-08T21:00:00.000Z')
    expect(shifted.loadWeightLb).toBe(35000)
    expect(shifted.checkpointIntervalMiles).toBe(25)
    expect(shifted.origin).toBe(analysis.origin)
    expect(shifted.destination).toBe(analysis.destination)
    expect(shifted.riskScales).toBe(analysis.riskScales)
  })

  it('takes arrival time, weather and risk for every checkpoint from the step', () => {
    const shifted = applyForecastStep(analysis, step(6))
    const before = analysis.routes[1]?.checkpoints[1]
    const after = shifted.routes[1]?.checkpoints[1]

    expect(before?.risk.level?.key).toBe('low')
    expect(after?.risk.level?.key).toBe('high')
    expect(after?.weather.windMph).toBe(40)
    expect(Date.parse(after?.arrivalTime ?? '') - Date.parse(before?.arrivalTime ?? '')).toBe(
      6 * 3_600_000,
    )
  })

  it('takes the route summary and verdict from the step', () => {
    const shifted = applyForecastStep(analysis, step(6))

    expect(analysis.routes[0]?.verdict.status).toBe('unsafe')
    expect(shifted.routes[0]?.verdict).toMatchObject({ status: 'recommended', rank: 1 })
    expect(shifted.routes[0]?.riskSummary).toMatchObject({ lowMiles: 100, noTravelMiles: 0 })
    expect(shifted.routes[0]?.arrivalTime).toBe('2026-12-09T01:10:00Z')
  })

  it('takes the recommendation from the step', () => {
    expect(applyForecastStep(analysis, step(6)).recommendation).toMatchObject({
      status: 'recommended',
      recommendedRouteId: 'route-1',
    })
    expect(applyForecastStep(analysis, step(30)).recommendation).toMatchObject({
      status: 'no_safe_route',
      recommendedRouteId: null,
    })
  })

  it('keeps geometry, positions, distances and travel times exactly as they were', () => {
    const shifted = applyForecastStep(analysis, step(12))

    shifted.routes.forEach((route, routeIndex) => {
      const original = analysis.routes[routeIndex]
      expect(route.encodedPolyline).toBe(original?.encodedPolyline)
      expect(route.durationSeconds).toBe(original?.durationSeconds)
      expect(route.distanceMiles).toBe(original?.distanceMiles)
      route.checkpoints.forEach((checkpoint, index) => {
        const base = original?.checkpoints[index]
        expect(checkpoint).toMatchObject({
          checkpointId: base?.checkpointId,
          latitude: base?.latitude,
          longitude: base?.longitude,
          distanceFromOriginMiles: base?.distanceFromOriginMiles,
          distanceToNextMiles: base?.distanceToNextMiles,
        })
      })
    })
  })

  it('counts the checkpoints with and without a forecast at that hour', () => {
    expect(applyForecastStep(analysis, step(12)).weather).toMatchObject({
      availableCount: 12,
      unavailableCount: 0,
    })
    expect(applyForecastStep(analysis, step(48)).weather).toMatchObject({
      availableCount: 0,
      unavailableCount: 12,
    })
  })

  it('shows a step without a forecast as unavailable, never as Low', () => {
    const shifted = applyForecastStep(analysis, step(48))

    for (const route of shifted.routes) {
      expect(route.verdict.status).toBe('not_assessed')
      expect(route.riskSummary).toMatchObject({ unknownMiles: 100, lowMiles: 0 })
      for (const checkpoint of route.checkpoints) {
        expect(checkpoint.risk).toMatchObject({ assessed: false, level: null })
        expect(checkpoint.weather.status).toBe('unavailable')
      }
    }
    expect(shifted.recommendation.status).toBe('weather_unavailable')
  })

  it('does not change the analysis it was given', () => {
    const copy = structuredClone(analysis)

    applyForecastStep(analysis, step(24))

    expect(analysis).toEqual(copy)
  })

  it('refuses a step from a different trip rather than showing it under the wrong checkpoint', () => {
    const wrong = { ...step(6), routes: [...step(6).routes].reverse() }

    expect(() => applyForecastStep(analysis, wrong)).toThrow(/does not match route/)
  })
})
