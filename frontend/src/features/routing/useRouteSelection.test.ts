import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { makeAnalysis } from '../../test/fixtures'
import { makeTimeline } from '../../test/timelineFixtures'
import type { TripAnalysis } from '../../types/trip'
import { applyForecastStep } from '../forecast/forecastView'
import { defaultRouteId, useRouteSelection } from './useRouteSelection'

describe('defaultRouteId', () => {
  it('is the recommended route', () => {
    expect(defaultRouteId(makeAnalysis('recommended'))).toBe('route-2')
  })

  it('is the first route when nothing is recommended', () => {
    expect(defaultRouteId(makeAnalysis('no_safe_route'))).toBe('route-1')
  })

  it('is null without results', () => {
    expect(defaultRouteId(null)).toBeNull()
  })
})

describe('useRouteSelection', () => {
  it('selects nothing without results', () => {
    const { result } = renderHook(() => useRouteSelection(null))

    expect(result.current.route).toBeNull()
    expect(result.current.checkpoint).toBeNull()
  })

  it('starts on the recommended route with no checkpoint chosen', () => {
    const { result } = renderHook(() => useRouteSelection(makeAnalysis()))

    expect(result.current.route?.routeId).toBe('route-2')
    expect(result.current.checkpoint).toBeNull()
  })

  it('selecting a route clears the chosen checkpoint', () => {
    const analysis = makeAnalysis()
    const { result } = renderHook(() => useRouteSelection(analysis))

    act(() => result.current.selectCheckpoint('route-2-cp-3'))
    expect(result.current.checkpoint?.checkpointId).toBe('route-2-cp-3')

    act(() => result.current.selectRoute('route-3'))
    expect(result.current.route?.routeId).toBe('route-3')
    expect(result.current.checkpoint).toBeNull()
  })

  it('ignores a checkpoint that is not on the selected route', () => {
    const analysis = makeAnalysis()
    const { result } = renderHook(() => useRouteSelection(analysis))

    act(() => result.current.selectCheckpoint('route-1-cp-2'))

    expect(result.current.checkpoint).toBeNull()
  })

  it('starts again on the recommended route when new results arrive', () => {
    const first = makeAnalysis('recommended')
    const { result, rerender } = renderHook(
      ({ analysis }: { analysis: TripAnalysis }) => useRouteSelection(analysis),
      {
        initialProps: { analysis: first },
      },
    )
    act(() => result.current.selectRoute('route-3'))
    act(() => result.current.selectCheckpoint('route-3-cp-2'))

    rerender({ analysis: makeAnalysis('recommended') })

    expect(result.current.route?.routeId).toBe('route-2')
    expect(result.current.checkpoint).toBeNull()
  })

  it('keeps the choice while the same results stay on screen', () => {
    const analysis = makeAnalysis()
    const { result, rerender } = renderHook(({ a }: { a: TripAnalysis }) => useRouteSelection(a), {
      initialProps: { a: analysis },
    })
    act(() => result.current.selectRoute('route-3'))

    rerender({ a: analysis })

    expect(result.current.route?.routeId).toBe('route-3')
  })

  it('gives the ids of the route and checkpoint that are chosen', () => {
    const analysis = makeAnalysis()
    const { result } = renderHook(() => useRouteSelection(analysis))
    expect(result.current).toMatchObject({ routeId: 'route-2', checkpointId: null })

    act(() => result.current.selectCheckpoint('route-2-cp-3'))

    expect(result.current).toMatchObject({ routeId: 'route-2', checkpointId: 'route-2-cp-3' })
  })

  it('has no ids without results', () => {
    const { result } = renderHook(() => useRouteSelection(null))

    expect(result.current).toMatchObject({ route: null, routeId: null, checkpointId: null })
  })

  describe('with a later forecast hour on screen', () => {
    const planned = makeAnalysis()
    const step = makeTimeline().steps[6]
    if (!step) throw new Error('no step')
    const later = applyForecastStep(planned, step)

    it('hands back the route and checkpoint as they are at that hour', () => {
      const { result } = renderHook(() => useRouteSelection(planned, later))
      act(() => result.current.selectRoute('route-2'))
      act(() => result.current.selectCheckpoint('route-2-cp-2'))

      expect(result.current.route).toBe(later.routes[1])
      expect(result.current.checkpoint).toBe(later.routes[1]?.checkpoints[1])
      expect(result.current.checkpoint?.risk.level?.key).toBe('high') // planned: low
    })

    it('keeps the chosen route and checkpoint when the hour changes', () => {
      const { result, rerender } = renderHook(
        ({ view }: { view: TripAnalysis }) => useRouteSelection(planned, view),
        { initialProps: { view: planned } },
      )
      act(() => result.current.selectRoute('route-3'))
      act(() => result.current.selectCheckpoint('route-3-cp-2'))

      rerender({ view: later })

      expect(result.current).toMatchObject({ routeId: 'route-3', checkpointId: 'route-3-cp-2' })
      expect(result.current.route).toBe(later.routes[2])
    })

    it('does not jump to the route that is recommended at the later hour', () => {
      // Planned: Route 2 is recommended. At +6 h the recommendation moves to Route 1.
      const { result } = renderHook(() => useRouteSelection(planned, later))

      expect(later.recommendation.recommendedRouteId).toBe('route-1')
      expect(result.current.routeId).toBe('route-2')
    })

    it('starts over on a new analysis', () => {
      const { result, rerender } = renderHook(
        ({ trip, view }: { trip: TripAnalysis; view: TripAnalysis }) =>
          useRouteSelection(trip, view),
        { initialProps: { trip: planned, view: later } },
      )
      act(() => result.current.selectRoute('route-3'))

      const next = makeAnalysis()
      rerender({ trip: next, view: next })

      expect(result.current.routeId).toBe('route-2')
    })
  })
})
