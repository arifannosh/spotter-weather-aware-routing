import { describe, expect, it } from 'vitest'
import { readEnv } from './env'

describe('readEnv', () => {
  it('falls back to the local backend URL when nothing is configured', () => {
    expect(readEnv({}).apiBaseUrl).toBe('http://localhost:8000')
  })

  it('treats a blank URL like an unset one', () => {
    expect(readEnv({ VITE_API_BASE_URL: '   ' }).apiBaseUrl).toBe('http://localhost:8000')
  })

  it('removes trailing slashes so paths can be appended safely', () => {
    expect(readEnv({ VITE_API_BASE_URL: 'https://api.example.com//' }).apiBaseUrl).toBe(
      'https://api.example.com',
    )
  })

  it('rejects a value that is not a URL, naming the variable', () => {
    expect(() => readEnv({ VITE_API_BASE_URL: 'not a url' })).toThrow(/VITE_API_BASE_URL/)
  })

  it('returns undefined for a missing or blank Google Maps key', () => {
    expect(readEnv({}).googleMapsApiKey).toBeUndefined()
    expect(readEnv({ VITE_GOOGLE_MAPS_API_KEY: '  ' }).googleMapsApiKey).toBeUndefined()
  })

  it('returns a configured Google Maps key trimmed', () => {
    expect(readEnv({ VITE_GOOGLE_MAPS_API_KEY: ' abc123 ' }).googleMapsApiKey).toBe('abc123')
  })
})

describe('readEnv map ID', () => {
  it("falls back to Google's demo map ID when none is set", () => {
    expect(readEnv({}).googleMapId).toBe('DEMO_MAP_ID')
    expect(readEnv({ VITE_GOOGLE_MAPS_MAP_ID: '   ' }).googleMapId).toBe('DEMO_MAP_ID')
  })

  it('returns a configured map ID trimmed', () => {
    expect(readEnv({ VITE_GOOGLE_MAPS_MAP_ID: ' my-map ' }).googleMapId).toBe('my-map')
  })
})
