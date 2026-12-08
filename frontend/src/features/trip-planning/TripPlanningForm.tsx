import Button from '@mui/material/Button'
import CircularProgress from '@mui/material/CircularProgress'
import FormControl from '@mui/material/FormControl'
import FormHelperText from '@mui/material/FormHelperText'
import FormLabel from '@mui/material/FormLabel'
import InputAdornment from '@mui/material/InputAdornment'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Typography from '@mui/material/Typography'
import { useState, type FormEvent } from 'react'
import { CHECKPOINT_INTERVALS, type CheckpointInterval, type TripRequest } from '../../types/trip'
import { AddressField } from './AddressField'
import {
  defaultFormValues,
  isCheckpointInterval,
  validateTripForm,
  type TripFormErrors,
  type TripFormField,
  type TripFormValues,
} from './tripFormModel'

interface TripPlanningFormProps {
  /** True while an analysis is running. Generate is then disabled; changing the interval cancels and restarts it. */
  loading: boolean
  /** True once routes are on screen. Changing the interval then re-runs the analysis straight away. */
  hasResults: boolean
  onGenerate: (request: TripRequest) => void
  /** The current time; replaceable so tests are not tied to the clock. */
  now?: () => Date
}

/**
 * The trip inputs. All checking is done by `validateTripForm`; this component only holds what the user
 * typed, shows the messages, and hands a finished request to `onGenerate`.
 */
export function TripPlanningForm({
  loading,
  hasResults,
  onGenerate,
  now = () => new Date(),
}: TripPlanningFormProps) {
  const [values, setValues] = useState<TripFormValues>(() => defaultFormValues(now()))
  const [errors, setErrors] = useState<TripFormErrors>({})

  function setValue<K extends keyof TripFormValues>(key: K, value: TripFormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }))
    // A message goes away as soon as the user starts fixing that field.
    const field: TripFormField | null =
      key === 'origin' || key === 'destination' || key === 'loadWeightLb'
        ? key
        : key === 'departureDate' || key === 'departureTime'
          ? 'departureTime'
          : null
    if (field) setErrors((current) => ({ ...current, [field]: undefined }))
  }

  function generate(candidate: TripFormValues) {
    const result = validateTripForm(candidate, now())
    setErrors(result.errors)
    if (result.request) onGenerate(result.request)
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!loading) generate(values)
  }

  function handleInterval(next: CheckpointInterval) {
    const updated = { ...values, checkpointIntervalMiles: next }
    setValues(updated)
    if (hasResults) generate(updated)
  }

  return (
    <form onSubmit={handleSubmit} noValidate aria-label="Trip details">
      <Stack spacing={2.5}>
        <Typography variant="h6" component="h2">
          Plan a trip
        </Typography>

        <AddressField
          id="trip-origin"
          label="Origin"
          value={values.origin}
          onChange={(value) => setValue('origin', value)}
          error={errors.origin}
        />
        <AddressField
          id="trip-destination"
          label="Destination"
          value={values.destination}
          onChange={(value) => setValue('destination', value)}
          error={errors.destination}
        />

        <Stack direction="row" spacing={1.5}>
          <TextField
            id="trip-date"
            label="Departure date"
            type="date"
            value={values.departureDate}
            onChange={(event) => setValue('departureDate', event.target.value)}
            error={Boolean(errors.departureTime)}
            required
            sx={{ flex: 1 }}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            id="trip-time"
            label="Departure time"
            type="time"
            value={values.departureTime}
            onChange={(event) => setValue('departureTime', event.target.value)}
            error={Boolean(errors.departureTime)}
            required
            sx={{ flex: 1 }}
            slotProps={{ inputLabel: { shrink: true } }}
          />
        </Stack>
        {errors.departureTime && (
          <FormHelperText error sx={{ mt: -1.5 }}>
            {errors.departureTime}
          </FormHelperText>
        )}

        <TextField
          id="trip-load"
          label="Load weight"
          value={values.loadWeightLb}
          onChange={(event) => setValue('loadWeightLb', event.target.value)}
          error={Boolean(errors.loadWeightLb)}
          helperText={errors.loadWeightLb ?? 'Pounds. Heavier loads are more sensitive to wind.'}
          required
          slotProps={{
            htmlInput: { inputMode: 'numeric' },
            input: { endAdornment: <InputAdornment position="end">lb</InputAdornment> },
          }}
        />

        <FormControl>
          <FormLabel id="trip-interval-label" sx={{ mb: 0.5 }}>
            Checkpoint interval
          </FormLabel>
          <ToggleButtonGroup
            exclusive
            fullWidth
            size="small"
            color="primary"
            value={values.checkpointIntervalMiles}
            onChange={(_event, next: unknown) => {
              // Clicking the chosen button again would give null; one interval always stays selected.
              if (typeof next === 'number' && isCheckpointInterval(next)) handleInterval(next)
            }}
            aria-labelledby="trip-interval-label"
          >
            {CHECKPOINT_INTERVALS.map((interval) => (
              <ToggleButton key={interval} value={interval}>
                {interval} mi
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          <FormHelperText>
            Weather is checked every {values.checkpointIntervalMiles} miles along each route.
            {hasResults ? ' Changing this updates the results.' : ''}
          </FormHelperText>
        </FormControl>

        <Button
          type="submit"
          variant="contained"
          size="large"
          disabled={loading}
          startIcon={
            loading ? <CircularProgress size={18} color="inherit" aria-hidden /> : undefined
          }
        >
          {loading ? 'Generating…' : 'Generate routes'}
        </Button>
      </Stack>
    </form>
  )
}
