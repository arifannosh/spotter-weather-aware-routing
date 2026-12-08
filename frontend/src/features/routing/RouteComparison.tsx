import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import type { RoutePlan } from '../../types/trip'
import { RouteCard } from './RouteCard'
import { routeColor } from './routeColors'

interface RouteComparisonProps {
  routes: RoutePlan[]
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

/** The routes side by side. Cards stack on a phone and sit in a row on a wide screen. */
export function RouteComparison({ routes, selectedRouteId, onSelectRoute }: RouteComparisonProps) {
  return (
    <Box component="section" aria-labelledby="route-comparison-heading">
      <Typography id="route-comparison-heading" variant="h6" component="h2" sx={{ mb: 1.5 }}>
        Compare routes
      </Typography>
      <Box
        sx={{
          display: 'grid',
          gap: 2,
          gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fit, minmax(260px, 1fr))' },
        }}
      >
        {routes.map((route, index) => (
          <RouteCard
            key={route.routeId}
            route={route}
            color={routeColor(index)}
            selected={route.routeId === selectedRouteId}
            onSelect={onSelectRoute}
          />
        ))}
      </Box>
    </Box>
  )
}
