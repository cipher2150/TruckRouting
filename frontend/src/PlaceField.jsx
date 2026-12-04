import { useEffect, useState } from 'react'
import { Autocomplete, TextField } from '@mui/material'
import { getJSON } from './lib.js'

// Address/place search backed by /api/geocode (TomTom), debounced so typing doesn't burn the daily quota.
export default function PlaceField({ label, value, onChange }) {
  const [input, setInput] = useState('')
  const [options, setOptions] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  // Nothing to search for: too short, or the text is just the picked place's label.
  const idle = input.trim().length < 2 || input === value?.label

  useEffect(() => {
    if (idle) return
    const ctrl = new AbortController()
    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const { results } = await getJSON('/api/geocode', { q: input }, ctrl.signal)
        // Keep the current pick listed (MUI warns otherwise) without duplicating it.
        setOptions(value ? [value, ...results.filter((r) => r.label !== value.label)] : results)
        setError('')
      } catch (e) {
        if (e.name !== 'AbortError') setError(e.message)
      } finally {
        if (!ctrl.signal.aborted) setLoading(false)
      }
    }, 300)
    return () => {
      clearTimeout(timer)
      ctrl.abort()
    }
  }, [idle, input, value])

  return (
    <Autocomplete
      value={value}
      onChange={(_, v) => onChange(v)}
      inputValue={input}
      onInputChange={(_, v) => setInput(v)}
      options={idle ? (value ? [value] : []) : options}
      filterOptions={(x) => x}
      getOptionLabel={(o) => o.label}
      isOptionEqualToValue={(a, b) => a.lat === b.lat && a.lon === b.lon}
      loading={loading}
      noOptionsText={input.trim().length < 2 ? 'Type a city, address or place' : 'No matches'}
      renderInput={(params) => <TextField {...params} label={label} required error={!!error} helperText={error} />}
    />
  )
}
