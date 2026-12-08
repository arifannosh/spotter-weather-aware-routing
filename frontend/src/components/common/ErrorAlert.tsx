import Alert from '@mui/material/Alert'
import AlertTitle from '@mui/material/AlertTitle'
import Button from '@mui/material/Button'
import type { ReactNode } from 'react'

interface ErrorAlertProps {
  title: string
  children: ReactNode
  /** When given, a Try again button is shown. */
  onRetry?: () => void
}

/** A failure the user can read and act on. `role="alert"` makes screen readers announce it straight away. */
export function ErrorAlert({ title, children, onRetry }: ErrorAlertProps) {
  return (
    <Alert
      severity="error"
      role="alert"
      action={
        onRetry ? (
          <Button color="inherit" size="small" onClick={onRetry}>
            Try again
          </Button>
        ) : undefined
      }
    >
      <AlertTitle>{title}</AlertTitle>
      {children}
    </Alert>
  )
}
