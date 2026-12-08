export interface LatLng {
  lat: number
  lng: number
}

export interface Bounds {
  north: number
  south: number
  east: number
  west: number
}

/**
 * Decodes a route line in Google's encoded polyline format (precision 5). Doing this here, instead of in
 * the Maps library, lets the page work out the map's bounds before the map has loaded.
 * Returns an empty list for text that is not a valid encoded line.
 */
export function decodePolyline(encoded: string): LatLng[] {
  const points: LatLng[] = []
  let index = 0
  let lat = 0
  let lng = 0

  const readValue = (): number | null => {
    let result = 0
    let shift = 0
    for (;;) {
      if (index >= encoded.length) return null
      const chunk = encoded.charCodeAt(index++) - 63
      if (chunk < 0 || chunk > 63) return null
      result |= (chunk & 0x1f) << shift
      shift += 5
      if (chunk < 0x20) break
      if (shift > 30) return null
    }
    return result & 1 ? ~(result >> 1) : result >> 1
  }

  while (index < encoded.length) {
    const dLat = readValue()
    const dLng = dLat === null ? null : readValue()
    if (dLat === null || dLng === null) return []
    lat += dLat
    lng += dLng
    points.push({ lat: lat / 1e5, lng: lng / 1e5 })
  }
  return points
}

/** The smallest box holding every point, or null when there are none. Does not handle the antimeridian. */
export function boundsOf(points: readonly LatLng[]): Bounds | null {
  const [first, ...rest] = points
  if (!first) return null
  const bounds: Bounds = { north: first.lat, south: first.lat, east: first.lng, west: first.lng }
  for (const { lat, lng } of rest) {
    bounds.north = Math.max(bounds.north, lat)
    bounds.south = Math.min(bounds.south, lat)
    bounds.east = Math.max(bounds.east, lng)
    bounds.west = Math.min(bounds.west, lng)
  }
  return bounds
}
