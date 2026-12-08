import AppBar from '@mui/material/AppBar'
import Box from '@mui/material/Box'
import Chip from '@mui/material/Chip'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'
import type { StatusTone, TripStatus } from '../../features/trip-planning/tripStatus'

/** Dark text on a white chip: each colour keeps at least 4.5:1 contrast on white. */
const TONE_COLORS: Record<StatusTone, string> = {
  neutral: '#37474f',
  progress: '#0d47a1',
  good: '#1b5e20',
  warning: '#bf360c',
  error: '#b71c1c',
}

/** A plain route-and-pin mark. It is a placeholder shape, not a brand logo. */
function LogoMark() {
  return (
    <Box
      component="svg"
      viewBox="0 0 24 24"
      width={30}
      height={30}
      aria-hidden
      focusable="false"
      sx={{ flexShrink: 0 }}
    >
      <circle cx="6" cy="18" r="2.5" fill="#fff" />
      <path
        d="M6 15.5C6 9 18 15 18 8.5"
        fill="none"
        stroke="#fff"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path d="M18 2.5a4 4 0 0 1 4 4c0 3-4 7-4 7s-4-4-4-7a4 4 0 0 1 4-4z" fill="#fff" />
      <circle cx="18" cy="6.5" r="1.5" fill="#1565c0" />
    </Box>
  )
}

/** Top bar: mark, product name, and the current trip status (announced politely when it changes). */
export function AppHeader({ status }: { status: TripStatus }) {
  return (
    <AppBar position="static" elevation={0}>
      <Toolbar sx={{ gap: 1.5, flexWrap: 'wrap', py: 0.5 }}>
        <LogoMark />
        <Typography
          variant="h6"
          component="h1"
          sx={{ flexGrow: 1, fontSize: { xs: '1.05rem', sm: '1.25rem' } }}
        >
          Weather-Aware Truck Routing
        </Typography>
        <Box role="status" aria-live="polite" aria-label="Trip status">
          <Chip
            label={status.label}
            sx={{ bgcolor: 'common.white', color: TONE_COLORS[status.tone], fontWeight: 700 }}
          />
        </Box>
      </Toolbar>
    </AppBar>
  )
}
