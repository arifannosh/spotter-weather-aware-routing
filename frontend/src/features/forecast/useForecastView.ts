import { useCallback, useDeferredValue, useMemo, useState } from 'react'
import { MAX_FORECAST_OFFSET_HOURS } from '../../types/forecast'
import type { TripAnalysis } from '../../types/trip'
import { applyForecastStep } from './forecastView'
import {
  useForecastTimeline,
  type ForecastTimelineState,
  type LoadForecastTimeline,
} from './useForecastTimeline'

interface Chosen {
  /** The analysis the hour was chosen on. A choice never carries over to different results. */
  analysis: TripAnalysis
  offsetHours: number
}

export interface ForecastView {
  /** Where the slider sits, 0 to 48. Always 0 for new results. */
  offsetHours: number
  setOffsetHours: (hours: number) => void
  resetOffset: () => void
  /** The trip for the chosen hour: the analysis itself at 0, else the server's re-assessment. */
  view: TripAnalysis | null
  /** True while the screen still shows an earlier hour because the new one is being worked out. */
  updating: boolean
  timeline: ForecastTimelineState
  retryTimeline: () => void
}

function clampHours(hours: number): number {
  if (!Number.isFinite(hours)) return 0
  return Math.min(MAX_FORECAST_OFFSET_HOURS, Math.max(0, Math.round(hours)))
}

/** The trip at one hour, with what it was built from. */
interface Built {
  analysis: TripAnalysis
  offsetHours: number
  view: TripAnalysis
}

/**
 * The slider's state and the trip it produces. At 0 hours the view is the analysis itself, so it is always
 * exactly what the user asked for and works without the timeline. For any later hour the view is that
 * hour's step applied to the analysis.
 *
 * The slider position updates at once, but the (much larger) view follows through `useDeferredValue`, so
 * dragging stays smooth: React drops the hours it did not have time to draw. The deferral only ever applies
 * to hours of the same results: when new results arrive, the view switches to them straight away, never
 * showing an old hour of different results.
 */
export function useForecastView(
  analysis: TripAnalysis | null,
  load?: LoadForecastTimeline,
): ForecastView {
  const { state: timeline, retry: retryTimeline } = useForecastTimeline(analysis, load)
  const [chosen, setChosen] = useState<Chosen | null>(null)

  // Without the timeline only the planned departure can be shown, so the position is 0 whatever was chosen.
  const ready = timeline.status === 'ready'
  const offsetHours =
    ready && chosen !== null && chosen.analysis === analysis ? chosen.offsetHours : 0

  // Building a view is cheap (one pass over the checkpoints); what is costly is drawing it. So the view is
  // built for every hour at once, and only the drawing is allowed to lag behind the slider.
  const built = useMemo<Built | null>(() => {
    if (analysis === null) return null
    if (offsetHours === 0 || timeline.status !== 'ready') {
      return { analysis, offsetHours: 0, view: analysis }
    }
    const step = timeline.timeline.steps[offsetHours]
    return step?.offsetHours === offsetHours
      ? { analysis, offsetHours, view: applyForecastStep(analysis, step) }
      : { analysis, offsetHours: 0, view: analysis }
  }, [analysis, offsetHours, timeline])
  const deferredBuilt = useDeferredValue(built)
  const shown =
    deferredBuilt !== null && deferredBuilt.analysis === analysis ? deferredBuilt : built

  const setOffsetHours = useCallback(
    (hours: number) => {
      if (analysis) setChosen({ analysis, offsetHours: clampHours(hours) })
    },
    [analysis],
  )
  const resetOffset = useCallback(() => setOffsetHours(0), [setOffsetHours])

  return {
    offsetHours,
    setOffsetHours,
    resetOffset,
    view: shown?.view ?? null,
    updating: shown !== built,
    timeline,
    retryTimeline,
  }
}
