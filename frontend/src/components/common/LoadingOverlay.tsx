import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

interface LoadingOverlayProps {
  loading: boolean
  /** Said aloud to screen-reader users and shown next to the spinner. */
  label: string
  children: ReactNode
}

/** Dims the content and shows a spinner on top while `loading`. The content stays in place, so nothing jumps. */
export function LoadingOverlay({ loading, label, children }: LoadingOverlayProps) {
  return (
    <Box sx={{ position: 'relative' }} aria-busy={loading}>
      <Box
        sx={{
          opacity: loading ? 0.45 : 1,
          pointerEvents: loading ? 'none' : 'auto',
          transition: 'opacity 150ms',
        }}
      >
        {children}
      </Box>
      {loading && (
        <Box
          role="status"
          sx={{ position: 'absolute', inset: 0, display: 'flex', justifyContent: 'center', pt: 8 }}
        >
          <Stack
            direction="row"
            spacing={1.5}
            sx={{
              alignItems: 'center',
              alignSelf: 'flex-start',
              bgcolor: 'background.paper',
              boxShadow: 3,
              borderRadius: 2,
              px: 2.5,
              py: 1.5,
            }}
          >
            <CircularProgress size={22} aria-hidden />
            <Typography sx={{ fontWeight: 600 }}>{label}</Typography>
          </Stack>
        </Box>
      )}
    </Box>
  )
}
