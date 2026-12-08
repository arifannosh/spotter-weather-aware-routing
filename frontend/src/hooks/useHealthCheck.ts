import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../services/apiClient'
import { fetchHealth } from '../services/healthService'
import type { HealthResponse } from '../types/health'

export type HealthCheckState =
  | { status: 'loading' }
  | { status: 'success'; data: HealthResponse }
  | { status: 'error'; message: string }

export interface UseHealthCheckResult {
  state: HealthCheckState
  retry: () => void
}

/** Checks the backend health endpoint on mount and exposes a manual retry. */
export function useHealthCheck(): UseHealthCheckResult {
  const [state, setState] = useState<HealthCheckState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    fetchHealth(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ status: 'success', data })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return // unmounted or superseded by a retry
        const message = error instanceof ApiError ? error.message : 'An unexpected error occurred.'
        setState({ status: 'error', message })
      },
    )

    return () => controller.abort()
  }, [attempt])

  const retry = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((current) => current + 1)
  }, [])

  return { state, retry }
}
