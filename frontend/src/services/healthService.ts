import type { HealthResponse } from '../types/health'
import { ApiError, apiRequest } from './apiClient'

function isHealthResponse(value: unknown): value is HealthResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'status' in value &&
    typeof value.status === 'string' &&
    'service' in value &&
    typeof value.service === 'string'
  )
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const data = await apiRequest('/api/health/', { signal })
  if (!isHealthResponse(data)) {
    throw new ApiError('The health endpoint returned an unexpected response.', {
      code: 'invalid_response',
    })
  }
  return data
}
