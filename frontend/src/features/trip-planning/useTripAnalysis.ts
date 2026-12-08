import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { requestTripAnalysis } from '../../services/tripAnalysisService'
import type { TripAnalysis, TripRequest } from '../../types/trip'

export type TripAnalysisState =
  | { status: 'idle' }
  /** `previous` keeps the last result on screen while a new one loads (for example after an interval change). */
  | { status: 'loading'; request: TripRequest; previous: TripAnalysis | null }
  | { status: 'success'; request: TripRequest; analysis: TripAnalysis }
  | {
      status: 'error'
      request: TripRequest
      code: string
      message: string
      previous: TripAnalysis | null
    }

export type AnalyzeTrip = (request: TripRequest, signal: AbortSignal) => Promise<TripAnalysis>

export interface UseTripAnalysisResult {
  state: TripAnalysisState
  /** Starts an analysis, cancelling any one still running. */
  run: (request: TripRequest) => void
  /** Repeats the most recent request (used after an error). */
  retry: () => void
}

/** The analysis shown on screen right now, if any: the new one, or the last good one while loading or after an error. */
export function currentAnalysis(state: TripAnalysisState): TripAnalysis | null {
  switch (state.status) {
    case 'success':
      return state.analysis
    case 'loading':
    case 'error':
      return state.previous
    case 'idle':
      return null
  }
}

const UNEXPECTED_ERROR = 'Something went wrong while analysing the trip. Please try again.'

/**
 * Runs the trip analysis and tracks its progress. A newer request cancels an older one, and a cancelled
 * request can never overwrite the state (so rapid interval changes always end on the last one chosen).
 */
export function useTripAnalysis(analyze: AnalyzeTrip = requestTripAnalysis): UseTripAnalysisResult {
  const [state, setState] = useState<TripAnalysisState>({ status: 'idle' })
  const controllerRef = useRef<AbortController | null>(null)
  const lastRequestRef = useRef<TripRequest | null>(null)

  useEffect(() => () => controllerRef.current?.abort(), [])

  const run = useCallback(
    (request: TripRequest) => {
      controllerRef.current?.abort()
      const controller = new AbortController()
      controllerRef.current = controller
      lastRequestRef.current = request

      setState((previous) => ({ status: 'loading', request, previous: currentAnalysis(previous) }))

      analyze(request, controller.signal).then(
        (analysis) => {
          if (!controller.signal.aborted) setState({ status: 'success', request, analysis })
        },
        (error: unknown) => {
          if (controller.signal.aborted) return
          const code = error instanceof ApiError ? error.code : 'unexpected_error'
          const message = error instanceof ApiError ? error.message : UNEXPECTED_ERROR
          setState((previous) => ({
            status: 'error',
            request,
            code,
            message,
            previous: currentAnalysis(previous),
          }))
        },
      )
    },
    [analyze],
  )

  const retry = useCallback(() => {
    if (lastRequestRef.current) run(lastRequestRef.current)
  }, [run])

  return { state, run, retry }
}
