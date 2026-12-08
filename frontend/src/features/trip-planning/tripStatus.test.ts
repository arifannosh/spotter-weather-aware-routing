import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import type { TripRequest } from '../../types/trip'
import { tripStatusOf } from './tripStatus'

const request: TripRequest = {
  origin: 'A',
  destination: 'B',
  departureTime: '2026-12-08T15:00:00.000Z',
  loadWeightLb: 1000,
  checkpointIntervalMiles: 25,
}

describe('tripStatusOf', () => {
  it('says no trip is planned before anything is requested', () => {
    expect(tripStatusOf({ status: 'idle' })).toEqual({ label: 'No trip planned', tone: 'neutral' })
  })

  it('says routes are being analysed while loading, with or without earlier results', () => {
    expect(tripStatusOf({ status: 'loading', request, previous: null }).label).toBe(
      'Analysing routes…',
    )
    expect(tripStatusOf({ status: 'loading', request, previous: makeAnalysis() }).tone).toBe(
      'progress',
    )
  })

  it('names the recommended route', () => {
    expect(
      tripStatusOf({ status: 'success', request, analysis: makeAnalysis('recommended') }),
    ).toEqual({
      label: 'Recommended: Route 2',
      tone: 'good',
    })
  })

  it('reports no safe route as an error, never as good news', () => {
    const status = tripStatusOf({
      status: 'success',
      request,
      analysis: makeAnalysis('no_safe_route'),
    })

    expect(status).toEqual({ label: 'No safe route', tone: 'error' })
  })

  it('reports unavailable weather as a warning', () => {
    const status = tripStatusOf({
      status: 'success',
      request,
      analysis: makeAnalysis('weather_unavailable'),
    })

    expect(status).toEqual({ label: 'Weather unavailable', tone: 'warning' })
  })

  it('reports a failed analysis', () => {
    const status = tripStatusOf({
      status: 'error',
      request,
      code: 'x',
      message: 'm',
      previous: null,
    })

    expect(status).toEqual({ label: 'Analysis failed', tone: 'error' })
  })

  describe('at a later forecast hour', () => {
    const planned = makeAnalysis('recommended')
    const closed = makeAnalysis('no_safe_route')

    it('describes the hour being shown, not the planned departure', () => {
      const state = { status: 'success', request, analysis: planned } as const

      expect(tripStatusOf(state, closed)).toEqual({ label: 'No safe route', tone: 'error' })
      expect(tripStatusOf(state, makeAnalysis('weather_unavailable')).label).toBe(
        'Weather unavailable',
      )
    })

    it('is unchanged without a shown trip', () => {
      const state = { status: 'success', request, analysis: planned } as const

      expect(tripStatusOf(state, null)).toEqual(tripStatusOf(state))
    })

    it('does not change how loading, error or idle read', () => {
      expect(tripStatusOf({ status: 'idle' }, closed).label).toBe('No trip planned')
      expect(tripStatusOf({ status: 'loading', request, previous: planned }, closed).label).toBe(
        'Analysing routes…',
      )
    })
  })
})
