import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { CheckpointWeather, UnavailableReason } from '../../types/trip'
import { formatDateTime, formatPrecipitation, formatWind } from '../../utils/format'

const UNAVAILABLE_TEXT: Record<UnavailableReason, string> = {
  beyond_forecast_horizon:
    'The truck reaches this checkpoint after the end of the available forecast.',
  before_forecast_window: 'The truck reaches this checkpoint before the available forecast starts.',
  missing_data: 'The weather service has no complete forecast for the hour the truck arrives.',
}

function Reading({ label, value }: { label: string; value: string }) {
  return (
    <Box sx={{ flex: 1, minWidth: 90 }}>
      <Typography variant="caption" color="text.secondary" component="div">
        {label}
      </Typography>
      <Typography variant="h6" component="div" sx={{ fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </Typography>
    </Box>
  )
}

interface WeatherReadoutProps {
  weather: CheckpointWeather
}

/** The forecast for the moment the truck is expected at a checkpoint, or a clear reason there is none. */
export function WeatherReadout({ weather }: WeatherReadoutProps) {
  if (weather.status === 'unavailable') {
    return (
      <Alert severity="warning" variant="outlined" role="note">
        <strong>No forecast for this checkpoint.</strong>{' '}
        {weather.unavailableReason ? UNAVAILABLE_TEXT[weather.unavailableReason] : ''} Its risk is
        not assessed, and it is not treated as low risk.
      </Alert>
    )
  }

  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap' }}>
        <Reading label="Wind" value={formatWind(weather.windMph)} />
        <Reading label="Rain" value={formatPrecipitation(weather.rainInchesPerHour)} />
        <Reading label="Snow" value={formatPrecipitation(weather.snowInchesPerHour)} />
      </Stack>
      {weather.forecastTime && (
        <Typography variant="caption" color="text.secondary">
          Forecast for the hour at {formatDateTime(weather.forecastTime)} (the closest hour to the
          arrival time)
        </Typography>
      )}
    </Stack>
  )
}
