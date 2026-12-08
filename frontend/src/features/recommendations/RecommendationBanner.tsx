import Alert from '@mui/material/Alert'
import AlertTitle from '@mui/material/AlertTitle'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'
import { RiskChip } from '../risk/RiskChip'
import type { RoutePlan, TripAnalysis } from '../../types/trip'
import { formatAverageRisk, formatDateTime, formatDuration, formatMiles } from '../../utils/format'

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary" component="div">
        {label}
      </Typography>
      <Typography component="div" sx={{ fontWeight: 600 }}>
        {children}
      </Typography>
    </Box>
  )
}

function RecommendedStats({ route }: { route: RoutePlan }) {
  const { riskSummary } = route
  return (
    <Stack
      direction="row"
      spacing={3}
      useFlexGap
      sx={{ flexWrap: 'wrap', mt: 1.5, alignItems: 'center' }}
    >
      <Stat label="Distance">{formatMiles(route.distanceMiles)}</Stat>
      <Stat label="Travel time">{formatDuration(route.durationSeconds)}</Stat>
      <Stat label="Arrives">{formatDateTime(route.arrivalTime)}</Stat>
      <Stat label="Average risk">{formatAverageRisk(riskSummary.averageRisk)}</Stat>
      <Stat label="Highest risk on route">
        <RiskChip level={riskSummary.highestLevel} />
      </Stat>
    </Stack>
  )
}

interface RecommendationBannerProps {
  analysis: TripAnalysis
  onShowRoute: (routeId: string) => void
}

/**
 * The answer to "which route?". It says "safe" only when the answer is that there is no safe route: a
 * recommended route is the best available option, and may still contain Moderate, High or Severe stretches.
 */
export function RecommendationBanner({ analysis, onShowRoute }: RecommendationBannerProps) {
  const { recommendation } = analysis
  const route = analysis.routes.find((r) => r.routeId === recommendation.recommendedRouteId)

  if (recommendation.status === 'recommended' && route) {
    return (
      <Alert
        severity="success"
        variant="outlined"
        icon={false}
        sx={{ borderWidth: 2, alignItems: 'flex-start' }}
        role="region"
        aria-label="Recommended route"
      >
        <AlertTitle sx={{ fontSize: '1.15rem' }}>
          Recommended: {route.name}
          {route.summary ? ` (${route.summary})` : ''}
        </AlertTitle>
        <Typography>{recommendation.message}</Typography>
        <RecommendedStats route={route} />
        {recommendation.caveats.map((caveat) => (
          <Alert key={caveat} severity="warning" variant="outlined" role="note" sx={{ mt: 1.5 }}>
            {caveat}
          </Alert>
        ))}
        {route.riskSummary.severeMiles > 0 && (
          <Alert severity="warning" variant="outlined" role="note" sx={{ mt: 1.5 }}>
            This is the best available option, not a risk-free one:{' '}
            {formatMiles(route.riskSummary.severeMiles)} of it is rated Severe.
          </Alert>
        )}
        <Button size="small" sx={{ mt: 1.5 }} onClick={() => onShowRoute(route.routeId)}>
          Show {route.name} on the map
        </Button>
      </Alert>
    )
  }

  const noSafeRoute = recommendation.status === 'no_safe_route'
  return (
    <Alert
      severity={noSafeRoute ? 'error' : 'warning'}
      variant="filled"
      icon={false}
      sx={{ alignItems: 'flex-start' }}
      role="region"
      aria-label="Recommendation"
    >
      <AlertTitle sx={{ fontSize: '1.15rem' }}>
        {noSafeRoute ? 'No safe route' : 'No route can be recommended'}
      </AlertTitle>
      <Typography>{recommendation.message}</Typography>
    </Alert>
  )
}
