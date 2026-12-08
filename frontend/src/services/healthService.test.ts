import { describe, expect, it, vi } from 'vitest'
import { ApiError } from './apiClient'
import { fetchHealth } from './healthService'

function stubFetchWith(body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(() =>
      Promise.resolve(
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    ),
  )
}

describe('fetchHealth', () => {
  it('returns the health payload from the backend', async () => {
    stubFetchWith({ status: 'ok', service: 'weather-aware-truck-routing-api' })

    await expect(fetchHealth()).resolves.toEqual({
      status: 'ok',
      service: 'weather-aware-truck-routing-api',
    })
  })

  it('rejects a payload that does not match the expected shape', async () => {
    stubFetchWith({ unexpected: true })

    const error = await fetchHealth().catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'invalid_response' })
  })
})
