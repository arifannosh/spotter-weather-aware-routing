import { useEffect, useRef, useState } from 'react'
import { useMapsServices } from '../../components/maps/mapsContext'
import { useDebouncedValue } from '../../hooks/useDebouncedValue'

export const SUGGESTION_DELAY_MS = 300
export const MIN_SUGGESTION_INPUT_LENGTH = 3

export interface PlaceSuggestions {
  /** Suggested addresses for what is typed, best first. Empty whenever suggestions are off or not yet loaded. */
  options: string[]
  /** `ready`: suggestions are on. `unavailable`: no Maps key, or Google refused the request. */
  status: 'ready' | 'unavailable'
  /** Call once the user has picked a suggestion; Google bills each typing session from one token. */
  endSession: () => void
}

interface Result {
  input: string
  options: string[]
}

/**
 * Address suggestions from Google's Places service. When the service is off (no Maps key) or fails (for
 * example the key may not allow the Places API), `status` becomes `unavailable` and the address field
 * simply stays a plain text box: typed addresses are still geocoded by the backend.
 */
export function usePlaceSuggestions(text: string): PlaceSuggestions {
  const { places } = useMapsServices()
  const typed = useDebouncedValue(text.trim(), SUGGESTION_DELAY_MS)
  const [result, setResult] = useState<Result | null>(null)
  const [failed, setFailed] = useState(false)
  const tokenRef = useRef<google.maps.places.AutocompleteSessionToken | null>(null)

  useEffect(() => {
    if (!places || failed || typed.length < MIN_SUGGESTION_INPUT_LENGTH) return
    let cancelled = false
    tokenRef.current ??= new places.AutocompleteSessionToken()

    places.AutocompleteSuggestion.fetchAutocompleteSuggestions({
      input: typed,
      sessionToken: tokenRef.current,
    }).then(
      ({ suggestions }) => {
        if (cancelled) return
        const options = suggestions.flatMap((suggestion) => {
          const label = suggestion.placePrediction?.text.text
          return label ? [label] : []
        })
        setResult({ input: typed, options })
      },
      () => {
        // The error is not logged or shown: its text can include request details. The field falls back to plain text.
        if (!cancelled) setFailed(true)
      },
    )

    return () => {
      cancelled = true
    }
  }, [places, typed, failed])

  const endSession = () => {
    tokenRef.current = null
  }

  const active = places !== null && !failed
  const showing = active && typed.length >= MIN_SUGGESTION_INPUT_LENGTH && result !== null
  return {
    options: showing ? result.options : [],
    status: active ? 'ready' : 'unavailable',
    endSession,
  }
}
