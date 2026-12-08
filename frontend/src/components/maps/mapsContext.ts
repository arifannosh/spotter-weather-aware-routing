import { createContext, useContext } from 'react'

export interface MapsServices {
  /** True when a browser Maps key is configured, so a map can be drawn at all. */
  configured: boolean
  /**
   * Google's Places library once it has loaded, else null (no key, still loading, or failed to load).
   * Address suggestions need it; everything else works without it.
   */
  places: google.maps.PlacesLibrary | null
}

export const NO_MAPS: MapsServices = { configured: false, places: null }

export const MapsServicesContext = createContext<MapsServices>(NO_MAPS)

export function useMapsServices(): MapsServices {
  return useContext(MapsServicesContext)
}
