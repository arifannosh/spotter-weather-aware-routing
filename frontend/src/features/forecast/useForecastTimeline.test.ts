import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { deferred } from '../../test/deferred'
import { makeAnalysis } from '../../test/fixtures'
import { makeTimeline } from '../../test/timelineFixtures'
import type { ForecastTimeline } from '../../types/forecast'
import type { TripAnalysis } from '../../types/trip'
import { useForecastTimeline, type LoadForecastTimeline } from './useForecastTimeline'

/** Lets the promises a hook has started settle before the test looks at the result. */
async function flush(): Promise<void> {
  await act(async () => {
    await Promise.resolve()
  })
}

describe('useForecastTimeline', () => {
  it('stays idle without an analysis and loads nothing', () => {
    const load = vi.fn<LoadForecastTimeline>()

    const { result } = renderHook(() => useForecastTimeline(null, load))

    expect(result.current.state).toEqual({ status: 'idle' })
    expect(load).not.toHaveBeenCalled()
  })

  it('loads as soon as there is an analysis, then is ready', async () => {
    const pending = deferred<ForecastTimeline>()
    const load = vi.fn<LoadForecastTimeline>(() => pending.promise)
    const analysis = makeAnalysis()

    const { result } = renderHook(() => useForecastTimeline(analysis, load))
    expect(result.current.state).toEqual({ status: 'loading' })
    expect(load).toHaveBeenCalledExactlyOnceWith(analysis, expect.any(AbortSignal))

    const timeline = makeTimeline()
    pending.resolve(timeline)
    await flush()
    expect(result.current.state).toEqual({ status: 'ready', timeline })
  })

  it('reports the backend error code and message', async () => {
    const load = vi.fn<LoadForecastTimeline>().mockRejectedValue(
      new ApiError('At most 300 checkpoints are allowed.', {
        code: 'validation_error',
        status: 400,
      }),
    )

    const analysis = makeAnalysis()

    const { result } = renderHook(() => useForecastTimeline(analysis, load))
    await flush()

    expect(result.current.state).toEqual({
      status: 'error',
      code: 'validation_error',
      message: 'At most 300 checkpoints are allowed.',
    })
  })

  it('does not leak the text of an unexpected failure', async () => {
    const load = vi
      .fn<LoadForecastTimeline>()
      .mockRejectedValue(new Error('secret internal detail'))

    const analysis = makeAnalysis()

    const { result } = renderHook(() => useForecastTimeline(analysis, load))
    await flush()

    expect(result.current.state).toMatchObject({ status: 'error', code: 'unexpected_error' })
    expect(JSON.stringify(result.current.state)).not.toContain('secret')
  })

  it('asks again on retry and recovers', async () => {
    const timeline = makeTimeline()
    const load = vi
      .fn<LoadForecastTimeline>()
      .mockRejectedValueOnce(new ApiError('Weather timed out.', { code: 'upstream_timeout' }))
      .mockResolvedValueOnce(timeline)
    const analysis = makeAnalysis()

    const { result } = renderHook(() => useForecastTimeline(analysis, load))
    await flush()
    expect(result.current.state.status).toBe('error')

    act(() => result.current.retry())
    expect(result.current.state).toEqual({ status: 'loading' })
    await flush()

    expect(result.current.state).toEqual({ status: 'ready', timeline })
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('never shows an old timeline for new results', async () => {
    const first = makeAnalysis()
    const second = makeAnalysis('no_safe_route')
    const secondPending = deferred<ForecastTimeline>()
    const load = vi
      .fn<LoadForecastTimeline>()
      .mockResolvedValueOnce(makeTimeline())
      .mockReturnValueOnce(secondPending.promise)

    const { result, rerender } = renderHook(
      ({ analysis }: { analysis: TripAnalysis }) => useForecastTimeline(analysis, load),
      { initialProps: { analysis: first } },
    )
    await flush()
    expect(result.current.state.status).toBe('ready')

    rerender({ analysis: second })

    expect(result.current.state).toEqual({ status: 'loading' })
  })

  it('cancels the request for results that were replaced, and ignores its late answer', async () => {
    const first = makeAnalysis()
    const second = makeAnalysis('no_safe_route')
    const stale = deferred<ForecastTimeline>()
    const signals: AbortSignal[] = []
    const load = vi
      .fn<LoadForecastTimeline>()
      .mockImplementationOnce((_analysis, signal) => {
        signals.push(signal)
        return stale.promise
      })
      .mockResolvedValueOnce(makeTimeline([0]))

    const { result, rerender } = renderHook(
      ({ analysis }: { analysis: TripAnalysis }) => useForecastTimeline(analysis, load),
      { initialProps: { analysis: first } },
    )
    rerender({ analysis: second })
    await flush()

    expect(signals[0]?.aborted).toBe(true)
    const current = result.current.state
    stale.resolve(makeTimeline())
    await flush()
    expect(result.current.state).toBe(current)
  })

  it('cancels a request that is still running when the screen goes away', () => {
    let signal: AbortSignal | undefined
    const load = vi.fn<LoadForecastTimeline>((_analysis, s) => {
      signal = s
      return new Promise(() => undefined)
    })

    const analysis = makeAnalysis()

    const { unmount } = renderHook(() => useForecastTimeline(analysis, load))
    unmount()

    expect(signal?.aborted).toBe(true)
  })

  it('hands out the same state object while nothing changes', () => {
    const analysis = makeAnalysis()
    const never: LoadForecastTimeline = () => new Promise(() => undefined)

    const { result, rerender } = renderHook(() => useForecastTimeline(analysis, never))
    const first = result.current.state
    rerender()

    expect(result.current.state).toBe(first)
  })
})
