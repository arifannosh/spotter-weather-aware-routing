import { useMemo } from 'react'
import type { TripAnalysis } from '../../types/trip'
import {
  heatPoints,
  summarizeHeat,
  type HeatPoint,
  type HeatSelection,
  type HeatSummary,
} from './heatLayers'

export interface Heatmap {
  /** The circles to draw, or null when the heatmap is off or there is no trip. */
  points: HeatPoint[] | null
  summary: HeatSummary | null
}

const NOTHING: Heatmap = { points: null, summary: null }

/** The heatmap for the trip at the chosen hour. Recomputed only when the trip or the layer changes. */
export function useHeatmap(view: TripAnalysis | null, selection: HeatSelection): Heatmap {
  return useMemo(() => {
    if (view === null || selection === 'off') return NOTHING
    const points = heatPoints(view, selection)
    return { points, summary: summarizeHeat(points) }
  }, [view, selection])
}
