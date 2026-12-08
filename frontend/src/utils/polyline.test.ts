import { describe, expect, it } from 'vitest'
import { boundsOf, decodePolyline } from './polyline'

describe('decodePolyline', () => {
  it("decodes the example from Google's polyline algorithm documentation", () => {
    const points = decodePolyline('_p~iF~ps|U_ulLnnqC_mqNvxq`@')
    expect(points).toEqual([
      { lat: 38.5, lng: -120.2 },
      { lat: 40.7, lng: -120.95 },
      { lat: 43.252, lng: -126.453 },
    ])
  })

  it('returns an empty list for an empty string', () => {
    expect(decodePolyline('')).toEqual([])
  })

  it('returns an empty list for text that is cut off or not a polyline', () => {
    expect(decodePolyline('_p~iF')).toEqual([]) // latitude without its longitude
    expect(decodePolyline('_p~iF~ps|')).toEqual([]) // longitude cut off mid-value
    expect(decodePolyline('hello world')).toEqual([])
  })
})

describe('boundsOf', () => {
  it('returns null when there are no points', () => {
    expect(boundsOf([])).toBeNull()
  })

  it('returns the box around all points', () => {
    expect(
      boundsOf([
        { lat: 41.8, lng: -87.6 },
        { lat: 39.7, lng: -104.9 },
        { lat: 40.5, lng: -95 },
      ]),
    ).toEqual({ north: 41.8, south: 39.7, east: -87.6, west: -104.9 })
  })

  it('returns a zero-size box for one point', () => {
    expect(boundsOf([{ lat: 1, lng: 2 }])).toEqual({ north: 1, south: 1, east: 2, west: 2 })
  })
})
