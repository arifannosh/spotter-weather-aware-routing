import Alert from '@mui/material/Alert'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { Place, TripAnalysis } from '../../types/trip'
import { formatDateTime, formatWeight } from '../../utils/format'

function partialMatchNote(label: string, place: Place): string | null {
  return place.partialMatch
    ? `${label} "${place.query}" was only partly matched. The closest match found was "${place.formattedAddress}". Check that this is the place you meant.`
    : null
}

/** What was analysed (where from and to, when, with what load), plus any warnings about how it was understood. */
export function TripSummary({ analysis }: { analysis: TripAnalysis }) {
  const warnings = [
    partialMatchNote('Origin', analysis.origin),
    partialMatchNote('Destination', analysis.destination),
    ...analysis.notices,
  ].filter((note): note is string => note !== null)

  return (
    <Stack spacing={1} aria-label="Trip summary" role="group">
      <Typography>
        <strong>{analysis.origin.formattedAddress}</strong> to{' '}
        <strong>{analysis.destination.formattedAddress}</strong>
      </Typography>
      <Typography variant="body2" color="text.secondary">
        Departing {formatDateTime(analysis.departureTime)}, load{' '}
        {formatWeight(analysis.loadWeightLb)}, checkpoints every {analysis.checkpointIntervalMiles}{' '}
        miles.
      </Typography>
      {warnings.map((warning) => (
        <Alert key={warning} severity="warning" variant="outlined" role="note">
          {warning}
        </Alert>
      ))}
    </Stack>
  )
}
