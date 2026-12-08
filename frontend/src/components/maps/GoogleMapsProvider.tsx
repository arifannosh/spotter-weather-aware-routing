import { APIProvider, useMapsLibrary } from '@vis.gl/react-google-maps'
import type { ReactNode } from 'react'
import { MapsServicesContext, NO_MAPS } from './mapsContext'

function PlacesBridge({ children }: { children: ReactNode }) {
  const places = useMapsLibrary('places')
  return (
    <MapsServicesContext.Provider value={{ configured: true, places }}>
      {children}
    </MapsServicesContext.Provider>
  )
}

interface GoogleMapsProviderProps {
  /** The browser Maps key. Without one nothing is loaded from Google and the map shows setup help. */
  apiKey: string | undefined
  children: ReactNode
}

/**
 * Loads the Google Maps script once for the whole page, and only when a key exists. Components below
 * read what is available through `useMapsServices`, so none of them has to know whether Maps is on.
 */
export function GoogleMapsProvider({ apiKey, children }: GoogleMapsProviderProps) {
  if (!apiKey) {
    return <MapsServicesContext.Provider value={NO_MAPS}>{children}</MapsServicesContext.Provider>
  }
  return (
    <APIProvider apiKey={apiKey}>
      <PlacesBridge>{children}</PlacesBridge>
    </APIProvider>
  )
}
