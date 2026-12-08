import type { ForecastStep } from '../../types/forecast'
import type { Checkpoint, RoutePlan, TripAnalysis } from '../../types/trip'

const HOUR_MS = 3_600_000

/** `iso` moved `hours` later, as an ISO 8601 UTC instant. */
export function addHours(iso: string, hours: number): string {
  return new Date(Date.parse(iso) + hours * HOUR_MS).toISOString()
}

/**
 * The trip as it would be if the truck left `step.offsetHours` later: the same routes, geometry and
 * checkpoints, with each checkpoint's arrival time, weather and risk, each route's risk summary and
 * verdict, and the recommendation taken from the server's re-assessment.
 *
 * It returns an ordinary `TripAnalysis`, so every existing component works on it unchanged. Anything the
 * shift does not change (route shape, distance, travel time, checkpoint position) is shared with `analysis`
 * rather than copied, so the map can tell that the lines did not move.
 */
export function applyForecastStep(analysis: TripAnalysis, step: ForecastStep): TripAnalysis {
  const routes = analysis.routes.map((route, routeIndex): RoutePlan => {
    const shifted = step.routes[routeIndex]
    if (shifted?.routeId !== route.routeId) {
      // `checkTimelineMatches` rejects this when the timeline is loaded, so reaching it is a programming error.
      throw new Error(`Forecast step ${step.offsetHours} h does not match route ${route.routeId}.`)
    }
    return {
      ...route,
      arrivalTime: shifted.arrivalTime,
      riskSummary: shifted.riskSummary,
      verdict: shifted.verdict,
      checkpoints: route.checkpoints.map((checkpoint, index): Checkpoint => {
        const moved = shifted.checkpoints[index]
        if (moved?.checkpointId !== checkpoint.checkpointId) {
          throw new Error(
            `Forecast step ${step.offsetHours} h does not match ${checkpoint.checkpointId}.`,
          )
        }
        return {
          ...checkpoint,
          arrivalTime: moved.arrivalTime,
          weather: moved.weather,
          risk: moved.risk,
        }
      }),
    }
  })

  const checkpoints = routes.flatMap((route) => route.checkpoints)
  const availableCount = checkpoints.filter((c) => c.weather.status === 'available').length

  return {
    ...analysis,
    departureTime: addHours(analysis.departureTime, step.offsetHours),
    routes,
    recommendation: step.recommendation,
    weather: {
      ...analysis.weather,
      availableCount,
      unavailableCount: checkpoints.length - availableCount,
    },
  }
}
