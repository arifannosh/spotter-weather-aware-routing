export interface AppEnv {
  /** Django API base URL without a trailing slash. */
  apiBaseUrl: string
  /** Browser-side Google Maps key. Undefined until configured; the map then shows setup help. */
  googleMapsApiKey: string | undefined
  /** Google Maps map ID, required for advanced markers. Falls back to Google's demo ID. */
  googleMapId: string
}

const DEFAULT_API_BASE_URL = 'http://localhost:8000'
/** The map ID Google's own samples use. It works for advanced markers but has no custom styling. */
const DEFAULT_GOOGLE_MAP_ID = 'DEMO_MAP_ID'

type RawEnv = Pick<
  ImportMetaEnv,
  'VITE_API_BASE_URL' | 'VITE_GOOGLE_MAPS_API_KEY' | 'VITE_GOOGLE_MAPS_MAP_ID'
>

/**
 * Reads and validates the public build-time environment. Takes the raw values as a parameter
 * so it can be tested without touching `import.meta.env`.
 */
export function readEnv(raw: RawEnv): AppEnv {
  const configuredUrl = raw.VITE_API_BASE_URL?.trim() || DEFAULT_API_BASE_URL

  try {
    new URL(configuredUrl)
  } catch {
    throw new Error(`VITE_API_BASE_URL is not a valid URL: "${configuredUrl}"`)
  }

  return {
    apiBaseUrl: configuredUrl.replace(/\/+$/, ''),
    googleMapsApiKey: raw.VITE_GOOGLE_MAPS_API_KEY?.trim() || undefined,
    googleMapId: raw.VITE_GOOGLE_MAPS_MAP_ID?.trim() || DEFAULT_GOOGLE_MAP_ID,
  }
}

export const env: AppEnv = readEnv(import.meta.env)
