import { useCallback, useState } from 'react'
import type { Checkpoint, RoutePlan, TripAnalysis } from '../../types/trip'

/** The route to show first: the recommended one, else the first route returned. */
export function defaultRouteId(analysis: TripAnalysis | null): string | null {
  if (!analysis) return null
  const { recommendedRouteId } = analysis.recommendation
  if (recommendedRouteId && analysis.routes.some((route) => route.routeId === recommendedRouteId)) {
    return recommendedRouteId
  }
  return analysis.routes[0]?.routeId ?? null
}

interface Choice {
  /** The analysis this choice was made on. A choice never carries over to a different set of results. */
  analysis: TripAnalysis
  routeId: string
  checkpointId: string | null
}

export interface RouteSelection {
  /** The chosen route as it is at the hour being shown. */
  route: RoutePlan | null
  /** The chosen checkpoint as it is at the hour being shown. */
  checkpoint: Checkpoint | null
  /** Which route and checkpoint, by id: stable while the forecast hour changes. */
  routeId: string | null
  checkpointId: string | null
  selectRoute: (routeId: string) => void
  selectCheckpoint: (checkpointId: string) => void
}

/**
 * Which route and checkpoint the user is looking at. New results always start on the recommended route with
 * no checkpoint chosen, because checkpoints are different for every analysis. Nothing is stored for that
 * reset: a choice simply stops applying once the analysis it was made on is replaced.
 *
 * The choice belongs to `analysis` (the trip as planned), but the route and checkpoint handed back come from
 * `view` (the same trip at the forecast hour on the slider). So moving the slider keeps the user on the same
 * route and checkpoint while their weather and risk change. `view` defaults to `analysis`.
 */
export function useRouteSelection(
  analysis: TripAnalysis | null,
  view: TripAnalysis | null = analysis,
): RouteSelection {
  const [choice, setChoice] = useState<Choice | null>(null)

  const active = choice !== null && choice.analysis === analysis ? choice : null
  const routeId = active?.routeId ?? defaultRouteId(analysis)
  const route = view?.routes.find((candidate) => candidate.routeId === routeId) ?? null
  const checkpoint =
    route?.checkpoints.find((candidate) => candidate.checkpointId === active?.checkpointId) ?? null

  const selectRoute = useCallback(
    (nextRouteId: string) => {
      if (analysis) setChoice({ analysis, routeId: nextRouteId, checkpointId: null })
    },
    [analysis],
  )

  const selectCheckpoint = useCallback(
    (checkpointId: string) => {
      if (analysis && routeId) setChoice({ analysis, routeId, checkpointId })
    },
    [analysis, routeId],
  )

  return {
    route,
    checkpoint,
    routeId: route?.routeId ?? null,
    checkpointId: checkpoint?.checkpointId ?? null,
    selectRoute,
    selectCheckpoint,
  }
}
