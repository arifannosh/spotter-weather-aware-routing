import { describe, expect, it, vi } from 'vitest'
import { ApiError, apiRequest } from './apiClient'

function stubFetch(result: () => Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(result)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('apiRequest', () => {
  it('returns the parsed JSON body of a successful GET', async () => {
    const fetchMock = stubFetch(() => Promise.resolve(jsonResponse({ hello: 'world' })))

    await expect(apiRequest('/api/ping/')).resolves.toEqual({ hello: 'world' })
    // No Content-Type on a bodyless request: it would force a CORS preflight.
    expect(fetchMock).toHaveBeenCalledWith(
      'http://api.test/api/ping/',
      expect.objectContaining({ method: 'GET', headers: { Accept: 'application/json' } }),
    )
  })

  it('sends a JSON body with the right headers on POST', async () => {
    const fetchMock = stubFetch(() => Promise.resolve(jsonResponse({ ok: true })))

    await apiRequest('/api/things/', { method: 'POST', body: { a: 1 } })

    expect(fetchMock).toHaveBeenCalledWith(
      'http://api.test/api/things/',
      expect.objectContaining({
        method: 'POST',
        body: '{"a":1}',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      }),
    )
  })

  it("maps the backend's error envelope to an ApiError", async () => {
    stubFetch(() =>
      Promise.resolve(
        jsonResponse(
          { error: { code: 'external_service_error', message: 'Upstream is down.' } },
          502,
        ),
      ),
    )

    await expect(apiRequest('/api/x/')).rejects.toMatchObject({
      name: 'ApiError',
      code: 'external_service_error',
      message: 'Upstream is down.',
      status: 502,
    })
  })

  it('falls back to a generic HTTP error when the error body is not an envelope', async () => {
    stubFetch(() => Promise.resolve(new Response('<html>Bad gateway</html>', { status: 502 })))

    await expect(apiRequest('/api/x/')).rejects.toMatchObject({ code: 'http_error', status: 502 })
  })

  it('reports an unreachable server as a network_error and keeps the cause', async () => {
    const cause = new TypeError('Failed to fetch')
    stubFetch(() => Promise.reject(cause))

    const error = await apiRequest('/api/x/').catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'network_error', cause })
  })

  it('reports a successful response with an invalid body as invalid_response', async () => {
    stubFetch(() => Promise.resolve(new Response('not json', { status: 200 })))

    await expect(apiRequest('/api/x/')).rejects.toMatchObject({ code: 'invalid_response' })
  })

  it('rethrows an AbortError untouched so callers can ignore cancelled requests', async () => {
    const abort = new DOMException('The operation was aborted.', 'AbortError')
    stubFetch(() => Promise.reject(abort))

    await expect(apiRequest('/api/x/')).rejects.toBe(abort)
  })
})
