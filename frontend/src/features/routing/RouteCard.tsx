import Box from '@mui/material/Box'
import Card from '@mui/material/Card'
import ButtonBase from '@mui/material/ButtonBase'
import CardContent from '@mui/material/CardContent'
import Chip from '@mui/material/Chip'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useId } from 'react'
import { RiskMilesBar, RiskMilesList } from '../risk/RiskMilesBar'
import type { RoutePlan, RouteStatus } from '../../types/trip'
import { formatAverageRisk, formatDateTime, formatDuration, formatMiles } from '../../utils/format'
import { screenReaderOnly } from '../../utils/screenReader'

const STATUS_CHIP: Record<
  RouteStatus,
  { label: (rank: number | null) => string; color: 'success' | 'default' | 'error' | 'warning' }
> = {
  recommended: { label: () => 'Recommended', color: 'success' },
  alternative: {
    label: (rank) => (rank ? `Alternative (rank ${rank})` : 'Alternative'),
    color: 'default',
  },
  unsafe: { label: () => 'Unavailable: No Travel', color: 'error' },
  not_assessed: { label: () => 'Not assessed: no forecast', color: 'warning' },
}

interface RouteCardProps {
  route: RoutePlan
  /** The line colour of this route on the map, repeated here so the card and the line match. */
  color: string
  selected: boolean
  onSelect: (routeId: string) => void
}

/** One route's numbers side by side with the others: distance, time, risk miles and recommendation status. */
export function RouteCard({ route, color, selected, onSelect }: RouteCardProps) {
  const { riskSummary, verdict } = route
  const status = STATUS_CHIP[verdict.status]
  const hintId = useId()
  const statusId = useId()
  const reasonId = useId()

  return (
    <Card
      component="article"
      aria-label={route.name}
      variant="outlined"
      sx={{
        // The button below stretches over the whole card, so a click anywhere chooses the route.
        position: 'relative',
        borderColor: selected ? color : 'divider',
        borderWidth: selected ? 2 : 1,
        opacity: verdict.status === 'unsafe' ? 0.9 : 1,
      }}
    >
      <CardContent>
        {/* The card is not itself a button: lists and numbers inside a button are not read properly. Only
            the title is the button (so its name is the visible text), stretched over the card for the mouse. */}
        <Stack spacing={1.5}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Box
              aria-hidden
              sx={{ width: 28, height: 6, borderRadius: 3, bgcolor: color, flexShrink: 0 }}
            />
            <Typography variant="subtitle1" component="h3" sx={{ fontWeight: 700, minWidth: 0 }}>
              <ButtonBase
                onClick={() => onSelect(route.routeId)}
                aria-pressed={selected}
                aria-describedby={`${hintId} ${statusId} ${reasonId}`}
                // No ripple: it would spread across the whole card, which is where the overlay below reaches.
                disableRipple
                sx={{
                  // A button is `position: relative` by default, which would keep the overlay inside the title.
                  // Static lets it reach out to the card (the nearest positioned parent).
                  position: 'static',
                  font: 'inherit',
                  fontWeight: 'inherit',
                  gap: 1,
                  maxWidth: '100%',
                  textAlign: 'left',
                  '&::after': { content: '""', position: 'absolute', inset: 0 },
                  '&:hover::after': { bgcolor: 'action.hover' },
                  '&.Mui-focusVisible::after': {
                    outline: '3px solid',
                    outlineColor: 'primary.main',
                    outlineOffset: -3,
                  },
                }}
              >
                <span>{route.name}</span>
                {route.summary && (
                  <Typography
                    component="span"
                    variant="body2"
                    color="text.secondary"
                    noWrap
                    sx={{ minWidth: 0 }}
                  >
                    {route.summary}
                  </Typography>
                )}
              </ButtonBase>
              {/* The button's purpose is its description, so the heading above reads as just the route's name. */}
              <Box component="span" id={hintId} sx={screenReaderOnly}>
                Show on map
              </Box>
            </Typography>
          </Stack>

          <Box>
            <Chip
              id={statusId}
              size="small"
              color={status.color}
              label={status.label(verdict.rank)}
            />
          </Box>

          <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap' }}>
            <Box>
              <Typography variant="caption" color="text.secondary" component="div">
                Distance
              </Typography>
              <Typography sx={{ fontWeight: 600 }}>{formatMiles(route.distanceMiles)}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary" component="div">
                Travel time
              </Typography>
              <Typography sx={{ fontWeight: 600 }}>
                {formatDuration(route.durationSeconds)}
              </Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary" component="div">
                Average risk
              </Typography>
              <Typography sx={{ fontWeight: 600 }}>
                {formatAverageRisk(riskSummary.averageRisk)}
              </Typography>
            </Box>
          </Stack>

          <Typography variant="caption" color="text.secondary">
            Arrives {formatDateTime(route.arrivalTime)}
          </Typography>

          <RiskMilesBar summary={riskSummary} />
          <RiskMilesList summary={riskSummary} />

          {!riskSummary.weatherComplete && riskSummary.assessedMiles > 0 && (
            <Typography variant="caption" color="warning.dark">
              No forecast for {formatMiles(riskSummary.unknownMiles)} of this route; that part is
              not assessed.
            </Typography>
          )}
          <Typography id={reasonId} variant="body2" color="text.secondary">
            {verdict.reason}
          </Typography>
        </Stack>
      </CardContent>
    </Card>
  )
}
