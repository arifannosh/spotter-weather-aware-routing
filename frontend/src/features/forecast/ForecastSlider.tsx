import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import LinearProgress from '@mui/material/LinearProgress'
import Paper from '@mui/material/Paper'
import Slider from '@mui/material/Slider'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { ErrorAlert } from '../../components/common/ErrorAlert'
import { MAX_FORECAST_OFFSET_HOURS } from '../../types/forecast'
import { formatDateTime } from '../../utils/format'
import { addHours } from './forecastView'
import type { ForecastTimelineState } from './useForecastTimeline'

const MARK_EVERY_HOURS = 6

const MARKS = Array.from({ length: MAX_FORECAST_OFFSET_HOURS / MARK_EVERY_HOURS + 1 }, (_, i) => {
  const value = i * MARK_EVERY_HOURS
  return { value, label: value === 0 ? '0' : `${value} h` }
})

/** An error that asking again cannot fix, because the same trip would be refused the same way. */
const NOT_RETRYABLE = new Set(['validation_error'])

interface ForecastSliderProps {
  /** Hours after the planned departure, 0 to 48. */
  offsetHours: number
  onChange: (hours: number) => void
  onReset: () => void
  /** The departure the user planned. The slider moves it later; it never changes. */
  plannedDeparture: string
  timeline: ForecastTimelineState
  onRetry: () => void
  /** Checkpoints without a forecast at the chosen hour, and all checkpoints, across every route. */
  unavailableCount: number
  totalCount: number
}

function NoForecastNotice({ unavailable, total }: { unavailable: number; total: number }) {
  if (unavailable === 0) return null
  const none = unavailable === total
  return (
    <Alert severity="warning" variant="outlined" role="note">
      {none
        ? 'No weather forecast is available for any checkpoint at this time, so no risk can be shown. Try an earlier hour.'
        : `No weather forecast is available for ${unavailable} of ${total} checkpoints at this time. Those stretches are shown as “No forecast”, never as Low risk.`}
    </Alert>
  )
}

/**
 * Moves the departure up to 48 hours later and re-assesses the whole trip for that time. The position is
 * always relative to the departure the user planned, and the time it gives is shown in words as well as on
 * the slider, so the control never depends on reading a tick mark.
 */
export function ForecastSlider({
  offsetHours,
  onChange,
  onReset,
  plannedDeparture,
  timeline,
  onRetry,
  unavailableCount,
  totalCount,
}: ForecastSliderProps) {
  const departure = (hours: number) => formatDateTime(addHours(plannedDeparture, hours))

  return (
    <Paper variant="outlined" component="section" aria-labelledby="forecast-heading" sx={{ p: 2 }}>
      <Stack spacing={1.5}>
        <Stack
          direction="row"
          sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1, flexWrap: 'wrap' }}
        >
          <Typography id="forecast-heading" variant="subtitle1" component="h3">
            Forecast time
          </Typography>
          <Button size="small" onClick={onReset} disabled={offsetHours === 0}>
            Back to planned departure
          </Button>
        </Stack>

        <Typography aria-live="polite">
          {offsetHours === 0 ? 'Planned departure: ' : `Leaving ${offsetHours} h later: `}
          <strong>{departure(offsetHours)}</strong>
        </Typography>

        <Slider
          aria-label="Hours after the planned departure"
          getAriaValueText={(hours) =>
            hours === 0
              ? `Planned departure, ${departure(0)}`
              : `${hours} ${hours === 1 ? 'hour' : 'hours'} after the planned departure, ${departure(hours)}`
          }
          valueLabelDisplay="auto"
          valueLabelFormat={(hours) => `+${hours} h`}
          min={0}
          max={MAX_FORECAST_OFFSET_HOURS}
          step={1}
          marks={MARKS}
          value={offsetHours}
          disabled={timeline.status !== 'ready'}
          onChange={(_event, value) =>
            onChange(typeof value === 'number' ? value : (value[0] ?? 0))
          }
          sx={{ mx: 1, width: 'calc(100% - 16px)' }}
        />

        {timeline.status === 'loading' && (
          <Stack spacing={0.5} role="status">
            <LinearProgress />
            <Typography variant="body2" color="text.secondary">
              Loading the 48-hour forecast…
            </Typography>
          </Stack>
        )}

        {timeline.status === 'error' && (
          <ErrorAlert
            title="The 48-hour forecast could not be loaded"
            onRetry={NOT_RETRYABLE.has(timeline.code) ? undefined : onRetry}
          >
            {timeline.message} The slider stays on the planned departure.
          </ErrorAlert>
        )}

        {timeline.status === 'ready' && (
          <>
            <NoForecastNotice unavailable={unavailableCount} total={totalCount} />
            <Typography variant="caption" color="text.secondary">
              {timeline.timeline.travelTimesNote}
            </Typography>
          </>
        )}
      </Stack>
    </Paper>
  )
}
