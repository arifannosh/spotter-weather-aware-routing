import { render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { GoogleMapsProvider } from './GoogleMapsProvider'
import { useMapsServices } from './mapsContext'

const library = vi.hoisted((): { places: object | null } => ({ places: null }))
const provider = vi.hoisted(() => ({ keys: [] as string[] }))

vi.mock('@vis.gl/react-google-maps', () => ({
  APIProvider: ({ apiKey, children }: { apiKey: string; children?: ReactNode }) => {
    provider.keys.push(apiKey)
    return <>{children}</>
  },
  useMapsLibrary: () => library.places,
}))

function Probe() {
  const { configured, places } = useMapsServices()
  return <p>{`configured=${configured} places=${places !== null}`}</p>
}

describe('GoogleMapsProvider', () => {
  it('loads nothing from Google without a key, and reports Maps as off', () => {
    provider.keys.length = 0
    render(
      <GoogleMapsProvider apiKey={undefined}>
        <Probe />
      </GoogleMapsProvider>,
    )

    expect(screen.getByText('configured=false places=false')).toBeInTheDocument()
    expect(provider.keys).toEqual([])
  })

  it('treats an empty key like no key', () => {
    provider.keys.length = 0
    render(
      <GoogleMapsProvider apiKey="">
        <Probe />
      </GoogleMapsProvider>,
    )

    expect(screen.getByText('configured=false places=false')).toBeInTheDocument()
    expect(provider.keys).toEqual([])
  })

  it('loads Maps with the key, and offers Places once it has loaded', () => {
    provider.keys.length = 0
    library.places = {}
    const { rerender } = render(
      <GoogleMapsProvider apiKey="test-key">
        <Probe />
      </GoogleMapsProvider>,
    )
    expect(screen.getByText('configured=true places=true')).toBeInTheDocument()
    expect(provider.keys[0]).toBe('test-key')

    library.places = null
    rerender(
      <GoogleMapsProvider apiKey="test-key">
        <Probe />
      </GoogleMapsProvider>,
    )
    expect(screen.getByText('configured=true places=false')).toBeInTheDocument()
  })
})
