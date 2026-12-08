import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import Card from '@mui/material/Card'
import CardContent from '@mui/material/CardContent'
import Chip from '@mui/material/Chip'
import CircularProgress from '@mui/material/CircularProgress'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useHealthCheck } from '../../hooks/useHealthCheck'

/** Shows whether the frontend can reach the backend. Rendering only; logic lives in the hook. */
export function HealthStatusCard() {
  const { state, retry } = useHealthCheck()

  return (
    <Card variant="outlined">
      <CardContent>
        <Typography variant="h6" component="h2" gutterBottom>
          Backend status
        </Typography>

        <div role="status" aria-live="polite">
          {state.status === 'loading' && (
            <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
              <CircularProgress size={20} aria-hidden />
              <Typography>Checking backend…</Typography>
            </Stack>
          )}

          {state.status === 'success' && (
            <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
              <Chip
                label={state.data.status === 'ok' ? 'Online' : state.data.status}
                color={state.data.status === 'ok' ? 'success' : 'warning'}
              />
              <Typography color="text.secondary">{state.data.service}</Typography>
            </Stack>
          )}

          {state.status === 'error' && (
            <Alert
              severity="error"
              action={
                <Button color="inherit" size="small" onClick={retry}>
                  Retry
                </Button>
              }
            >
              {state.message}
            </Alert>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
