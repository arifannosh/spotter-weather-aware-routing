import type { ApiErrorBody } from '../types/api'
import { env } from '../utils/env'

interface ApiErrorOptions {
  code: string
  status?: number
  cause?: unknown
}

/** Every failure of an API call (network, HTTP error, malformed body) surfaces as this type. */
export class ApiError extends Error {
  readonly code: string
  readonly status: number | undefined

  constructor(message: string, { code, status, cause }: ApiErrorOptions) {
    super(message, { cause })
    this.name = 'ApiError'
    this.code = code
    this.status = status
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  signal?: AbortSignal
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false
  const { error } = value
  return (
    typeof error === 'object' &&
    error !== null &&
    'code' in error &&
    typeof error.code === 'string' &&
    'message' in error &&
    typeof error.message === 'string'
  )
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body: unknown = await response.json()
    if (isApiErrorBody(body)) {
      return new ApiError(body.error.message, { code: body.error.code, status: response.status })
    }
  } catch {
    // Body was not JSON (e.g. a proxy error page): fall through to the generic error.
  }
  return new ApiError(`The server responded with an error (HTTP ${response.status}).`, {
    code: 'http_error',
    status: response.status,
  })
}

/**
 * Sends a request to the backend and returns the parsed JSON body as `unknown`.
 * Callers must validate the shape before use; this client never asserts a response type.
 * Aborted requests rethrow the original `AbortError` so callers can ignore them.
 */
export async function apiRequest(
  path: string,
  { method = 'GET', body, signal }: RequestOptions = {},
): Promise<unknown> {
  const hasBody = body !== undefined
  let response: Response

  try {
    response = await fetch(`${env.apiBaseUrl}${path}`, {
      method,
      // Content-Type is only sent with a body: it would make GETs trigger a CORS preflight.
      headers: hasBody
        ? { Accept: 'application/json', 'Content-Type': 'application/json' }
        : { Accept: 'application/json' },
      body: hasBody ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (cause) {
    if (isAbortError(cause)) throw cause
    throw new ApiError('Unable to reach the server. Check that the backend is running.', {
      code: 'network_error',
      cause,
    })
  }

  if (!response.ok) throw await toApiError(response)

  try {
    return (await response.json()) as unknown
  } catch (cause) {
    throw new ApiError('The server returned a response that is not valid JSON.', {
      code: 'invalid_response',
      status: response.status,
      cause,
    })
  }
}
