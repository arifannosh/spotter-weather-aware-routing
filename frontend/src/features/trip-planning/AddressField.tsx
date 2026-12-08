import Autocomplete from '@mui/material/Autocomplete'
import TextField from '@mui/material/TextField'
import { usePlaceSuggestions } from './usePlaceSuggestions'

interface AddressFieldProps {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  error?: string
  disabled?: boolean
}

/**
 * An address box that offers suggestions while the user types. It always accepts free text, so the form
 * works the same when suggestions are unavailable; the backend geocodes whatever is typed.
 */
export function AddressField({ id, label, value, onChange, error, disabled }: AddressFieldProps) {
  const { options, status, endSession } = usePlaceSuggestions(value)

  const hint =
    status === 'ready'
      ? 'Start typing, then pick a suggestion or keep your own text.'
      : 'Enter a full address, or a city and state.'

  return (
    <Autocomplete
      freeSolo
      disabled={disabled}
      options={options}
      // The suggestions are already filtered by Google; MUI's own filtering would hide valid ones.
      filterOptions={(all) => all}
      inputValue={value}
      onInputChange={(_event, next, reason) => {
        if (reason === 'reset') endSession()
        onChange(next)
      }}
      renderInput={(params) => (
        <TextField
          {...params}
          id={id}
          label={label}
          error={Boolean(error)}
          helperText={error ?? hint}
          required
          slotProps={{
            ...params.slotProps,
            htmlInput: { ...params.slotProps.htmlInput, maxLength: 200 },
          }}
        />
      )}
    />
  )
}
