import Box from '@mui/material/Box'
import Divider from '@mui/material/Divider'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { Checkpoint, Hazard, HazardAssessment, RoutePlan } from '../../types/trip'
import { formatDateTime, formatMiles, formatPrecipitation, formatWind } from '../../utils/format'
import { WeatherReadout } from '../weather/WeatherReadout'
import { RiskChip } from './RiskChip'

const HAZARD_NAMES: Record<Hazard, string> = { wind: 'Wind', rain: 'Rain', snow: 'Snow' }

function valueOf(hazard: HazardAssessment): string {
  return hazard.hazard === 'wind' ? formatWind(hazard.value) : formatPrecipitation(hazard.value)
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <Box sx={{ minWidth: 130 }}>
      <Typography variant="caption" color="text.secondary" component="div">
        {label}
      </Typography>
      <Typography sx={{ fontWeight: 600 }}>{value}</Typography>
    </Box>
  )
}

function HazardRisks({ checkpoint }: { checkpoint: Checkpoint }) {
  return (
    <Stack
      component="ul"
      spacing={1}
      sx={{ listStyle: 'none', p: 0, m: 0 }}
      aria-label="Risk by hazard"
    >
      {checkpoint.risk.hazards.map((hazard) => {
        const governing = checkpoint.risk.governingHazards.includes(hazard.hazard)
        return (
          <Box component="li" key={hazard.hazard}>
            <Stack
              direction="row"
              spacing={1.5}
              sx={{ alignItems: 'center', flexWrap: 'wrap' }}
              useFlexGap
            >
              <Typography sx={{ width: 56, fontWeight: governing ? 700 : 400 }}>
                {HAZARD_NAMES[hazard.hazard]}
              </Typography>
              <Typography sx={{ width: 100, fontVariantNumeric: 'tabular-nums' }}>
                {valueOf(hazard)}
              </Typography>
              <RiskChip level={hazard.level} />
              {governing && (
                <Typography variant="caption" color="text.secondary">
                  sets the overall level
                </Typography>
              )}
            </Stack>
            {hazard.loadRule && (
              <Typography
                variant="caption"
                color="text.secondary"
                component="div"
                sx={{ ml: 0, mt: 0.5 }}
              >
                Raised from {hazard.weatherLevel.label} to {hazard.level.label} by the load rule:{' '}
                {hazard.loadRule.description}.
              </Typography>
            )}
          </Box>
        )
      })}
    </Stack>
  )
}

interface CheckpointDetailsPanelProps {
  route: RoutePlan | null
  checkpoint: Checkpoint | null
}

/** Everything known about one checkpoint: where, when the truck gets there, the forecast, and why it has its risk. */
export function CheckpointDetailsPanel({ route, checkpoint }: CheckpointDetailsPanelProps) {
  if (!route || !checkpoint) {
    return (
      <Paper variant="outlined" sx={{ p: 2 }} component="section" aria-label="Checkpoint details">
        <Typography variant="h6" component="h2">
          Checkpoint details
        </Typography>
        <Typography color="text.secondary">
          {route
            ? 'Choose a checkpoint on the map or in the list above to see its forecast and risk.'
            : 'Generate routes, then choose a checkpoint to see its forecast and risk.'}
        </Typography>
      </Paper>
    )
  }

  const isDestination = checkpoint.distanceToNextMiles === null
  const { risk } = checkpoint

  return (
    <Paper
      variant="outlined"
      sx={{ p: 2 }}
      component="section"
      aria-labelledby="checkpoint-heading"
    >
      <Stack spacing={2}>
        <Box>
          <Typography id="checkpoint-heading" variant="h6" component="h2">
            Checkpoint at {formatMiles(checkpoint.distanceFromOriginMiles)}
            {isDestination ? ' (destination)' : ''}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            {route.name}
            {route.summary ? `, ${route.summary}` : ''}
          </Typography>
        </Box>

        <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap' }}>
          <Fact
            label="Distance from origin"
            value={formatMiles(checkpoint.distanceFromOriginMiles)}
          />
          <Fact
            label="Distance to next checkpoint"
            value={
              isDestination
                ? 'None (destination)'
                : formatMiles(checkpoint.distanceToNextMiles ?? 0)
            }
          />
          <Fact label="Estimated arrival" value={formatDateTime(checkpoint.arrivalTime)} />
          {risk.representedFromMiles !== null && risk.representedToMiles !== null && (
            <Fact
              label="Stretch of road it stands for"
              value={`mile ${risk.representedFromMiles.toFixed(1)} to ${risk.representedToMiles.toFixed(1)}`}
            />
          )}
        </Stack>

        <Divider />
        <Box>
          <Typography variant="subtitle2" component="h3" sx={{ mb: 1 }}>
            Forecast at arrival
          </Typography>
          <WeatherReadout weather={checkpoint.weather} />
        </Box>

        <Divider />
        <Box>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1 }}>
            <Typography variant="subtitle2" component="h3">
              Overall risk
            </Typography>
            <RiskChip level={risk.level} size="medium" />
          </Stack>
          {risk.assessed && <HazardRisks checkpoint={checkpoint} />}
          <Typography sx={{ mt: 1.5 }}>{risk.explanation}</Typography>
        </Box>
      </Stack>
    </Paper>
  )
}
