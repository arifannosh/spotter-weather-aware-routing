import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { deferred } from '../../test/deferred'
import { makeAnalysis } from '../../test/fixtures'
import type { TripAnalysis, TripRequest } from '../../types/trip'
import { currentAnalysis, useTripAnalysis, type AnalyzeTrip } from './useTripAnalysis'

const REQUEST: TripRequest = {
  origin: 'Chicago, IL',
  destination: 'Denver, CO',
  departureTime: '2026-12-08T15:00:00.000Z',
  loadWeightLb: 35000,
  checkpointIntervalMiles: 25,
}

/** Runs an action inside act() and lets the promises it starts settle before the test looks at the result. */
async function settle(action: () => void): Promise<void> {
  await act(async () => {
    action()
    await Promise.resolve()
  })
}

describe('useTripAnalysis', () => {
  it('starts idle', () => {
    const { result } = renderHook(() => useTripAnalysis(vi.fn()))

    expect(result.current.state).toEqual({ status: 'idle' })
  })

  it('moves from loading to success and passes the request on', async () => {
    const pending = deferred<TripAnalysis>()
    const analyze = vi.fn<AnalyzeTrip>(() => pending.promise)
    const { result } = renderHook(() => useTripAnalysis(analyze))

    act(() => result.current.run(REQUEST))
    expect(result.current.state).toEqual({ status: 'loading', request: REQUEST, previous: null })
    expect(analyze).toHaveBeenCalledWith(REQUEST, expect.any(AbortSignal))

    const analysis = makeAnalysis()
    await settle(() => pending.resolve(analysis))
    expect(result.current.state).toEqual({ status: 'success', request: REQUEST, analysis })
  })

  it('keeps the last results on screen while a new request loads', async () => {
    const first = makeAnalysis()
    const second = deferred<TripAnalysis>()
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockResolvedValueOnce(first)
      .mockReturnValueOnce(second.promise)
    const { result } = renderHook(() => useTripAnalysis(analyze))

    await settle(() => result.current.run(REQUEST))
    act(() => result.current.run({ ...REQUEST, checkpointIntervalMiles: 50 }))

    expect(result.current.state.status).toBe('loading')
    expect(currentAnalysis(result.current.state)).toBe(first)
  })

  it('reports the backend error code and message', async () => {
    const analyze = vi.fn<AnalyzeTrip>().mockRejectedValue(
      new ApiError('No location could be found for the destination.', {
        code: 'location_not_found',
        status: 422,
      }),
    )
    const { result } = renderHook(() => useTripAnalysis(analyze))

    await settle(() => result.current.run(REQUEST))

    expect(result.current.state).toEqual({
      status: 'error',
      request: REQUEST,
      code: 'location_not_found',
      message: 'No location could be found for the destination.',
      previous: null,
    })
  })

  it('does not show the text of an unexpected error', async () => {
    const analyze = vi.fn<AnalyzeTrip>().mockRejectedValue(new Error('secret internal detail'))
    const { result } = renderHook(() => useTripAnalysis(analyze))

    await settle(() => result.current.run(REQUEST))

    expect(result.current.state).toMatchObject({ status: 'error', code: 'unexpected_error' })
    expect(JSON.stringify(result.current.state)).not.toContain('secret internal detail')
  })

  it('keeps earlier results after a failure, so the interval change can be retried', async () => {
    const first = makeAnalysis()
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockResolvedValueOnce(first)
      .mockRejectedValueOnce(
        new ApiError('Weather service timed out.', { code: 'upstream_timeout', status: 504 }),
      )
    const { result } = renderHook(() => useTripAnalysis(analyze))

    await settle(() => result.current.run(REQUEST))
    await settle(() => result.current.run({ ...REQUEST, checkpointIntervalMiles: 10 }))

    expect(result.current.state.status).toBe('error')
    expect(currentAnalysis(result.current.state)).toBe(first)
  })

  it('lets only the newest request set the state, however the two finish', async () => {
    const slow = deferred<TripAnalysis>()
    const fast = deferred<TripAnalysis>()
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockReturnValueOnce(slow.promise)
      .mockReturnValueOnce(fast.promise)
    const { result } = renderHook(() => useTripAnalysis(analyze))
    const newest = { ...REQUEST, checkpointIntervalMiles: 50 as const }

    act(() => result.current.run(REQUEST))
    act(() => result.current.run(newest))
    const firstSignal = analyze.mock.calls[0]?.[1]
    expect(firstSignal?.aborted).toBe(true)

    const newestAnalysis = makeAnalysis('recommended')
    await settle(() => fast.resolve(newestAnalysis))
    await settle(() => slow.resolve(makeAnalysis('no_safe_route')))

    expect(result.current.state).toEqual({
      status: 'success',
      request: newest,
      analysis: newestAnalysis,
    })
  })

  it('ignores the failure of a request that was replaced', async () => {
    const old = deferred<TripAnalysis>()
    const current = deferred<TripAnalysis>()
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockReturnValueOnce(old.promise)
      .mockReturnValueOnce(current.promise)
    const { result } = renderHook(() => useTripAnalysis(analyze))

    act(() => result.current.run(REQUEST))
    act(() => result.current.run(REQUEST))
    await settle(() => old.reject(new DOMException('aborted', 'AbortError')))

    expect(result.current.state.status).toBe('loading')
  })

  it('retries the most recent request', async () => {
    const analyze = vi
      .fn<AnalyzeTrip>()
      .mockRejectedValueOnce(new ApiError('Down.', { code: 'upstream_unavailable', status: 502 }))
      .mockResolvedValueOnce(makeAnalysis())
    const { result } = renderHook(() => useTripAnalysis(analyze))

    await settle(() => result.current.run(REQUEST))
    await settle(() => result.current.retry())

    expect(analyze).toHaveBeenCalledTimes(2)
    expect(analyze.mock.calls[1]?.[0]).toEqual(REQUEST)
    expect(result.current.state.status).toBe('success')
  })

  it('does nothing when retry is called before any request', () => {
    const analyze = vi.fn<AnalyzeTrip>()
    const { result } = renderHook(() => useTripAnalysis(analyze))

    act(() => result.current.retry())

    expect(analyze).not.toHaveBeenCalled()
    expect(result.current.state.status).toBe('idle')
  })

  it('cancels the request in flight when the page is left', () => {
    const analyze = vi.fn<AnalyzeTrip>(() => new Promise<TripAnalysis>(() => undefined))
    const { result, unmount } = renderHook(() => useTripAnalysis(analyze))

    act(() => result.current.run(REQUEST))
    unmount()

    expect(analyze.mock.calls[0]?.[1].aborted).toBe(true)
  })
})

describe('currentAnalysis', () => {
  it('is null when nothing has loaded', () => {
    expect(currentAnalysis({ status: 'idle' })).toBeNull()
    expect(currentAnalysis({ status: 'loading', request: REQUEST, previous: null })).toBeNull()
  })
})
