import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { MapsServicesContext, NO_MAPS } from '../../components/maps/mapsContext'
import { AddressField } from './AddressField'

type Request = { input: string; sessionToken?: unknown }

/** A stand-in for Google's Places library. `fetch` decides what each lookup returns. */
function fakePlaces(fetch: (request: Request) => Promise<{ suggestions: unknown[] }>) {
  class SessionToken {}
  const fetchSpy = vi.fn(fetch)
  const places = {
    AutocompleteSessionToken: SessionToken,
    AutocompleteSuggestion: { fetchAutocompleteSuggestions: fetchSpy },
  } as unknown as google.maps.PlacesLibrary
  return { places, fetchSpy }
}

const suggestion = (text: string) => ({ placePrediction: { text: { text } } })

function Harness({ error }: { error?: string }) {
  const [value, setValue] = useState('')
  return <AddressField id="origin" label="Origin" value={value} onChange={setValue} error={error} />
}

function renderField(services = NO_MAPS, error?: string) {
  render(
    <MapsServicesContext.Provider value={services}>
      <Harness error={error} />
    </MapsServicesContext.Provider>,
  )
  return screen.getByRole('combobox', { name: /Origin/ })
}

describe('AddressField without suggestions', () => {
  it('is a plain text box that accepts any address', async () => {
    const input = renderField()

    await userEvent.type(input, '350 Fifth Avenue, New York')

    expect(input).toHaveValue('350 Fifth Avenue, New York')
    expect(screen.queryByRole('option')).not.toBeInTheDocument()
  })

  it('tells the user to enter the full address', () => {
    renderField()

    expect(screen.getByText('Enter a full address, or a city and state.')).toBeInTheDocument()
  })

  it('shows an error message in place of the hint', () => {
    renderField(NO_MAPS, 'Enter an origin.')

    expect(screen.getByText('Enter an origin.')).toBeInTheDocument()
    expect(screen.queryByText(/full address/)).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: /Origin/ })).toBeInvalid()
  })
})

describe('AddressField with suggestions', () => {
  it('offers Google’s suggestions after the user pauses typing', async () => {
    const { places, fetchSpy } = fakePlaces(() =>
      Promise.resolve({
        suggestions: [suggestion('Chicago, IL, USA'), suggestion('Chicago Heights, IL, USA')],
      }),
    )
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Chic')

    expect(await screen.findByRole('option', { name: 'Chicago, IL, USA' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Chicago Heights, IL, USA' })).toBeInTheDocument()
    // One lookup for the finished word, not one per keystroke.
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(fetchSpy.mock.calls[0]?.[0].input).toBe('Chic')
  })

  it('fills the box with the chosen suggestion', async () => {
    const { places } = fakePlaces(() =>
      Promise.resolve({ suggestions: [suggestion('Chicago, IL, USA')] }),
    )
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Chic')
    await userEvent.click(await screen.findByRole('option', { name: 'Chicago, IL, USA' }))

    expect(input).toHaveValue('Chicago, IL, USA')
  })

  it('keeps what the user typed when they ignore the suggestions', async () => {
    const { places } = fakePlaces(() =>
      Promise.resolve({ suggestions: [suggestion('Chicago, IL, USA')] }),
    )
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Chic{Enter}')

    expect(input).toHaveValue('Chic')
  })

  it('does not look anything up for fewer than three characters', async () => {
    const { places, fetchSpy } = fakePlaces(() => Promise.resolve({ suggestions: [] }))
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Ch')
    await new Promise((resolve) => setTimeout(resolve, 450))

    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('skips suggestions that carry no text', async () => {
    const { places } = fakePlaces(() =>
      Promise.resolve({ suggestions: [{ placePrediction: null }, suggestion('Denver, CO, USA')] }),
    )
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Den')

    expect(await screen.findAllByRole('option')).toHaveLength(1)
  })

  it('falls back to a plain text box when Google refuses the request', async () => {
    const { places, fetchSpy } = fakePlaces(() =>
      Promise.reject(new Error('REQUEST_DENIED key=secret')),
    )
    const input = renderField({ configured: true, places })

    await userEvent.type(input, 'Den')

    expect(
      await screen.findByText('Enter a full address, or a city and state.'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('option')).not.toBeInTheDocument()
    expect(document.body).not.toHaveTextContent('secret')
    // The text typed so far is untouched, and it stops asking after the first refusal.
    expect(input).toHaveValue('Den')
    await userEvent.type(input, 'v')
    await new Promise((resolve) => setTimeout(resolve, 450))
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('shows the suggestion hint while suggestions are on', async () => {
    const { places } = fakePlaces(() => Promise.resolve({ suggestions: [] }))
    renderField({ configured: true, places })

    await waitFor(() =>
      expect(screen.getByText(/pick a suggestion or keep your own text/)).toBeInTheDocument(),
    )
  })
})
