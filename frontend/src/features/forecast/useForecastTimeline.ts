import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { requestForecastTimeline } from '../../services/forecastTimelineService'
import type { ForecastTimeline } from '../../types/forecast'
import type { TripAnalysis } from '../../types/trip'

export type LoadForecastTimeline = (
  analysis: TripAnalysis,
  signal: AbortSignal,
) => Promise<ForecastTimeline>

export type ForecastTimelineState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'ready'; timeline: ForecastTimeline }
  | { status: 'error'; code: string; message: string }

export interface UseForecastTimelineResult {
  state: ForecastTimelineState
  /** Asks again after an error. */
  retry: () => void
}

/** What a stored result belongs to: one analysis, and one attempt at loading it. */
interface Stored {
  analysis: TripAnalysis
  attempt: number
  outcome: Exclude<ForecastTimelineState, { status: 'idle' } | { status: 'loading' }>
}

// One shared object for each of these states, so a render that changes nothing hands out the same state.
const IDLE: ForecastTimelineState = { status: 'idle' }
const LOADING: ForecastTimelineState = { status: 'loading' }

const UNEXPECTED_ERROR =
  'Something went wrong while loading the 48-hour forecast. Please try again.'

/**
 * Loads the 0 to 48 hour timeline for the analysis on screen, as soon as there is one. A result only
 * applies to the analysis it was loaded for, so new results are never shown with an old timeline: the
 * state simply reads as loading until the matching answer arrives. Superseded requests are cancelled.
 */
export function useForecastTimeline(
  analysis: TripAnalysis | null,
  load: LoadForecastTimeline = requestForecastTimeline,
): UseForecastTimelineResult {
  const [stored, setStored] = useState<Stored | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (analysis === null) return
    const controller = new AbortController()
    load(analysis, controller.signal).then(
      (timeline) => {
        if (!controller.signal.aborted) {
          setStored({ analysis, attempt, outcome: { status: 'ready', timeline } })
        }
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        setStored({
          analysis,
          attempt,
          outcome: {
            status: 'error',
            code: error instanceof ApiError ? error.code : 'unexpected_error',
            message: error instanceof ApiError ? error.message : UNEXPECTED_ERROR,
          },
        })
      },
    )
    return () => controller.abort()
  }, [analysis, attempt, load])

  const retry = useCallback(() => setAttempt((current) => current + 1), [])

  let state: ForecastTimelineState
  if (analysis === null) state = IDLE
  else if (stored?.analysis === analysis && stored.attempt === attempt) state = stored.outcome
  else state = LOADING

  return { state, retry }
}
