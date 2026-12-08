import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { makeAnalysis } from '../../test/fixtures'
import { makeTimeline } from '../../test/timelineFixtures'
import type { TripAnalysis } from '../../types/trip'
import type { LoadForecastTimeline } from './useForecastTimeline'
import { useForecastView } from './useForecastView'

const loadsTimeline: LoadForecastTimeline = () => Promise.resolve(makeTimeline())

async function readyView(analysis: TripAnalysis, load: LoadForecastTimeline = loadsTimeline) {
  const hook = renderHook(
    ({ trip }: { trip: TripAnalysis | null }) => useForecastView(trip, load),
    { initialProps: { trip: analysis } },
  )
  await act(async () => {
    await Promise.resolve()
  })
  return hook
}

describe('useForecastView', () => {
  it('starts on the planned departure, showing the analysis itself', async () => {
    const analysis = makeAnalysis()

    const { result } = await readyView(analysis)

    expect(result.current.offsetHours).toBe(0)
    expect(result.current.view).toBe(analysis)
    expect(result.current.timeline.status).toBe('ready')
    expect(result.current.updating).toBe(false)
  })

  it('has no view without an analysis', () => {
    const { result } = renderHook(() => useForecastView(null, vi.fn()))

    expect(result.current.view).toBeNull()
    expect(result.current.timeline.status).toBe('idle')
  })

  it('shows the re-assessed trip for the chosen hour', async () => {
    const analysis = makeAnalysis()
    const { result } = await readyView(analysis)

    act(() => result.current.setOffsetHours(6))

    expect(result.current.offsetHours).toBe(6)
    expect(result.current.view?.departureTime).toBe('2026-12-08T21:00:00.000Z')
    expect(result.current.view?.recommendation.recommendedRouteId).toBe('route-1')
    expect(analysis.recommendation.recommendedRouteId).toBe('route-2')
  })

  it('goes back to the analysis itself at hour 0', async () => {
    const analysis = makeAnalysis()
    const { result } = await readyView(analysis)
    act(() => result.current.setOffsetHours(30))
    expect(result.current.view).not.toBe(analysis)

    act(() => result.current.resetOffset())

    expect(result.current.offsetHours).toBe(0)
    expect(result.current.view).toBe(analysis)
  })

  it.each([
    [100, 48],
    [-3, 0],
    [Number.NaN, 0],
    [2.6, 3],
  ])('turns %s into a whole hour from 0 to 48 (%s)', async (asked, expected) => {
    const { result } = await readyView(makeAnalysis())

    act(() => result.current.setOffsetHours(asked))

    expect(result.current.offsetHours).toBe(expected)
  })

  it('reaches the last hour, where there may be no forecast', async () => {
    const { result } = await readyView(makeAnalysis())

    act(() => result.current.setOffsetHours(48))

    expect(result.current.view?.weather.unavailableCount).toBe(12)
    expect(result.current.view?.recommendation.status).toBe('weather_unavailable')
  })

  it('keeps the same view object while nothing it depends on changes', async () => {
    const analysis = makeAnalysis()
    const { result, rerender } = await readyView(analysis)
    act(() => result.current.setOffsetHours(6))
    const before = result.current.view

    rerender({ trip: analysis })

    // The map and lists rely on this identity to skip work when the slider has not moved.
    expect(result.current.view).toBe(before)
  })

  it('starts new results back at hour 0', async () => {
    const first = makeAnalysis()
    const second = makeAnalysis('no_safe_route')
    const { result, rerender } = await readyView(first)
    act(() => result.current.setOffsetHours(12))
    expect(result.current.offsetHours).toBe(12)

    rerender({ trip: second })

    expect(result.current.offsetHours).toBe(0)
    expect(result.current.view).toBe(second)
    expect(result.current.timeline.status).toBe('loading')
  })

  it('cannot move before the timeline has loaded', () => {
    const analysis = makeAnalysis()
    const never: LoadForecastTimeline = () => new Promise(() => undefined)
    const { result } = renderHook(() => useForecastView(analysis, never))

    act(() => result.current.setOffsetHours(12))

    expect(result.current.offsetHours).toBe(0)
    expect(result.current.view).toBe(analysis)
  })

  it('stays on the planned departure when the timeline cannot be loaded', async () => {
    const analysis = makeAnalysis()
    const failing = vi
      .fn<LoadForecastTimeline>()
      .mockRejectedValue(new ApiError('Weather timed out.', { code: 'upstream_timeout' }))

    const { result } = await readyView(analysis, failing)
    act(() => result.current.setOffsetHours(12))

    expect(result.current.timeline).toMatchObject({ status: 'error', code: 'upstream_timeout' })
    expect(result.current.offsetHours).toBe(0)
    expect(result.current.view).toBe(analysis)
  })

  it('recovers when the timeline is asked for again', async () => {
    const analysis = makeAnalysis()
    const load = vi
      .fn<LoadForecastTimeline>()
      .mockRejectedValueOnce(new ApiError('Weather timed out.', { code: 'upstream_timeout' }))
      .mockResolvedValueOnce(makeTimeline())
    const { result } = await readyView(analysis, load)

    act(() => result.current.retryTimeline())
    await act(async () => {
      await Promise.resolve()
    })
    act(() => result.current.setOffsetHours(6))

    expect(result.current.timeline.status).toBe('ready')
    expect(result.current.view?.departureTime).toBe('2026-12-08T21:00:00.000Z')
  })

  it('is not busy while it is only waiting for the timeline', () => {
    const analysis = makeAnalysis()
    const never: LoadForecastTimeline = () => new Promise(() => undefined)
    const { result, rerender } = renderHook(() => useForecastView(analysis, never))

    rerender()

    expect(result.current.updating).toBe(false)
  })

  it('shows new results straight away, not an old hour of them', async () => {
    const first = makeAnalysis()
    const second = makeAnalysis('no_safe_route')
    const { result, rerender } = await readyView(first)
    act(() => result.current.setOffsetHours(20))
    expect(result.current.view?.departureTime).toBe('2026-12-09T11:00:00.000Z')

    rerender({ trip: second })

    expect(result.current.view).toBe(second)
  })
})
