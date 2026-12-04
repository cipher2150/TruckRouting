// Shared constants and helpers for the UI.
// Index = risk level from the API (0 Low … 4 No Travel).
export const LEVELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel']
export const LEVEL_COLORS = ['#2e7d32', '#f9a825', '#ef6c00', '#c62828', '#6a1b9a']

export const CAUSES = { wind: 'Wind', 'wind+load': 'Wind with this load', rain: 'Rain', snow: 'Snow' }

export function fmtDuration(s) {
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : `${m}m`
}

export const fmtTime = (ts) =>
  new Date(ts * 1000).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' })

export const fmtMiles = (mi) => `${mi.toLocaleString()} mi`

export async function getJSON(path, params, signal) {
  const res = await fetch(`${path}?${new URLSearchParams(params)}`, { signal })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`)
  return body
}
