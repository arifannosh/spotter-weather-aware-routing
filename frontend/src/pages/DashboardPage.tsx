import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useState } from 'react'
import { ErrorAlert } from '../components/common/ErrorAlert'
import { LoadingOverlay } from '../components/common/LoadingOverlay'
import { AppFooter } from '../components/layout/AppFooter'
import { AppHeader } from '../components/layout/AppHeader'
import { DashboardLayout } from '../components/layout/DashboardLayout'
import { TripMap } from '../components/maps/TripMap'
import { ForecastSlider } from '../features/forecast/ForecastSlider'
import type { LoadForecastTimeline } from '../features/forecast/useForecastTimeline'
import { useForecastView } from '../features/forecast/useForecastView'
import { HealthStatusCard } from '../features/health/HealthStatusCard'
import { HeatmapControls } from '../features/heatmap/HeatmapControls'
import { HeatmapLegend } from '../features/heatmap/HeatmapLegend'
import { type HeatSelection } from '../features/heatmap/heatLayers'
import { useHeatmap } from '../features/heatmap/useHeatmap'
import { RecommendationBanner } from '../features/recommendations/RecommendationBanner'
import { CheckpointDetailsPanel } from '../features/risk/CheckpointDetailsPanel'
import { RiskLegend } from '../features/risk/RiskLegend'
import { CheckpointList } from '../features/routing/CheckpointList'
import { RouteComparison } from '../features/routing/RouteComparison'
import { useRouteSelection } from '../features/routing/useRouteSelection'
import { TripPlanningForm } from '../features/trip-planning/TripPlanningForm'
import { TripSummary } from '../features/trip-planning/TripSummary'
import { tripStatusOf } from '../features/trip-planning/tripStatus'
import {
  currentAnalysis,
  useTripAnalysis,
  type AnalyzeTrip,
} from '../features/trip-planning/useTripAnalysis'
import { env } from '../utils/env'

interface DashboardPageProps {
  /** Replaceable so tests can run the whole page without a network. */
  analyze?: AnalyzeTrip
  /** Same, for the 0 to 48 hour forecast timeline. */
  loadForecast?: LoadForecastTimeline
}

function EmptyState() {
  return (
    <Paper variant="outlined" sx={{ p: 3 }}>
      <Typography variant="h6" component="h2" gutterBottom>
        Plan a trip to see the weather risk
      </Typography>
      <Typography color="text.secondary">
        Enter an origin, a destination, when the truck leaves and how heavy the load is, then choose{' '}
        <strong>Generate routes</strong>. Each route is checked for wind, rain and snow at the time
        the truck is expected to reach each checkpoint, and the safest option is recommended.
      </Typography>
    </Paper>
  )
}

/** The whole screen. It wires the pieces together and holds no business logic of its own. */
export function DashboardPage({ analyze, loadForecast }: DashboardPageProps) {
  const { state, run, retry } = useTripAnalysis(analyze)
  const analysis = currentAnalysis(state)
  // `view` is the trip at the hour on the forecast slider: the analysis itself at 0 h, else the same routes
  // re-assessed for a later departure. Everything below reads it, so one slider moves the whole screen.
  const forecast = useForecastView(analysis, loadForecast)
  const view = forecast.view
  const selection = useRouteSelection(analysis, view)
  const [heatSelection, setHeatSelection] = useState<HeatSelection>('wind')
  const heatmap = useHeatmap(view, heatSelection)
  const loading = state.status === 'loading'

  return (
    <DashboardLayout
      header={<AppHeader status={tripStatusOf(state, view)} />}
      footer={<AppFooter weatherSource={analysis?.weather.source} />}
      sidebar={
        <Stack spacing={3}>
          <TripPlanningForm loading={loading} hasResults={analysis !== null} onGenerate={run} />
          <HealthStatusCard />
        </Stack>
      }
    >
      <Stack spacing={3}>
        {state.status === 'error' && (
          <ErrorAlert title="The trip could not be analysed" onRetry={retry}>
            {state.message}
            {state.previous ? ' The results below are from your previous request.' : ''}
          </ErrorAlert>
        )}

        {analysis === null || view === null ? (
          state.status !== 'error' && <EmptyState />
        ) : (
          <LoadingOverlay loading={loading} label="Updating routes and weather…">
            <Stack spacing={3} aria-busy={forecast.updating}>
              <TripSummary analysis={view} />
              <RecommendationBanner analysis={view} onShowRoute={selection.selectRoute} />

              <Box component="section" aria-labelledby="map-heading">
                <Typography id="map-heading" variant="h6" component="h2" sx={{ mb: 1.5 }}>
                  Map
                </Typography>
                <Stack spacing={1.5}>
                  <ForecastSlider
                    offsetHours={forecast.offsetHours}
                    onChange={forecast.setOffsetHours}
                    onReset={forecast.resetOffset}
                    plannedDeparture={analysis.departureTime}
                    timeline={forecast.timeline}
                    onRetry={forecast.retryTimeline}
                    unavailableCount={view.weather.unavailableCount}
                    totalCount={view.weather.availableCount + view.weather.unavailableCount}
                  />
                  <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                    <Typography id="heatmap-label" variant="subtitle2" component="span">
                      Heatmap
                    </Typography>
                    <HeatmapControls selection={heatSelection} onChange={setHeatSelection} />
                  </Stack>
                  <TripMap
                    analysis={analysis}
                    view={view}
                    heat={heatmap.points}
                    selectedRouteId={selection.routeId}
                    selectedCheckpointId={selection.checkpointId}
                    mapId={env.googleMapId}
                    onSelectRoute={selection.selectRoute}
                    onSelectCheckpoint={selection.selectCheckpoint}
                  />
                  <RiskLegend />
                  {heatmap.summary !== null && heatSelection !== 'off' && (
                    <HeatmapLegend
                      layer={heatSelection}
                      scale={view.riskScales[heatSelection]}
                      summary={heatmap.summary}
                      loadWeightLb={view.loadWeightLb}
                    />
                  )}
                </Stack>
              </Box>

              <RouteComparison
                routes={view.routes}
                selectedRouteId={selection.routeId}
                onSelectRoute={selection.selectRoute}
              />

              {selection.route && (
                <Box component="section" aria-labelledby="checkpoints-heading">
                  <Typography id="checkpoints-heading" variant="h6" component="h2" sx={{ mb: 1.5 }}>
                    Checkpoints on {selection.route.name}
                  </Typography>
                  <CheckpointList
                    checkpoints={selection.route.checkpoints}
                    selectedCheckpointId={selection.checkpointId}
                    onSelect={selection.selectCheckpoint}
                  />
                </Box>
              )}

              <CheckpointDetailsPanel route={selection.route} checkpoint={selection.checkpoint} />
            </Stack>
          </LoadingOverlay>
        )}
      </Stack>
    </DashboardLayout>
  )
}
