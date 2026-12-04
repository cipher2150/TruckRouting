import { useState } from 'react'
import { Box, Button, CircularProgress, InputAdornment, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'
import LocalShippingIcon from '@mui/icons-material/LocalShipping'
import PlaceField from './PlaceField.jsx'

const INTERVALS_MI = [10, 25, 50]
const MAX_DAYS_AHEAD = 7 // matches the server's forecast limit

// datetime-local wants local wall-clock time without a zone: "2026-12-04T18:30".
const toLocalInput = (d) => new Date(d - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)

export default function TripForm({ loading, onSubmit }) {
  const [origin, setOrigin] = useState(null)
  const [destination, setDestination] = useState(null)
  const [depart, setDepart] = useState(() => toLocalInput(new Date()))
  const [load, setLoad] = useState('')
  const [spacing, setSpacing] = useState(25)
  const [limits] = useState(() => ({
    min: toLocalInput(new Date()),
    max: toLocalInput(new Date(Date.now() + MAX_DAYS_AHEAD * 86_400_000)),
  }))

  const submit = (e) => {
    e.preventDefault()
    onSubmit({
      from: `${origin.lat},${origin.lon}`,
      to: `${destination.lat},${destination.lon}`,
      depart: new Date(depart).toISOString(),
      load,
      interval: spacing,
    })
  }

  return (
    <Box component="form" onSubmit={submit}>
      <Stack spacing={2}>
        <PlaceField label="Origin" value={origin} onChange={setOrigin} />
        <PlaceField label="Destination" value={destination} onChange={setDestination} />
        <Stack direction="row" spacing={1.5}>
          <TextField
            label="Departure"
            type="datetime-local"
            required
            fullWidth
            value={depart}
            onChange={(e) => setDepart(e.target.value)}
            slotProps={{ inputLabel: { shrink: true }, htmlInput: limits }}
          />
          <TextField
            label="Load weight"
            type="number"
            required
            value={load}
            onChange={(e) => setLoad(e.target.value)}
            sx={{ width: 170, flexShrink: 0 }}
            slotProps={{
              htmlInput: { min: 0, max: 200000, step: 500 },
              input: { endAdornment: <InputAdornment position="end">lb</InputAdornment> },
            }}
          />
        </Stack>
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>
            Weather checkpoint every
          </Typography>
          <ToggleButtonGroup
            exclusive
            fullWidth
            size="small"
            color="primary"
            value={spacing}
            onChange={(_, v) => v && setSpacing(v)}
            aria-label="Weather checkpoint interval"
          >
            {INTERVALS_MI.map((mi) => (
              <ToggleButton key={mi} value={mi}>
                {mi} mi
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Box>
        <Button
          type="submit"
          variant="contained"
          size="large"
          disabled={loading || !origin || !destination}
          startIcon={loading ? <CircularProgress size={18} color="inherit" /> : <LocalShippingIcon />}
        >
          {loading ? 'Checking weather along routes…' : 'Find safest route'}
        </Button>
      </Stack>
    </Box>
  )
}
