// INR-aware formatting helpers. India uses the lakh/crore grouping (1,23,456.00)
// and the ₹ symbol — Intl's 'en-IN' locale handles the grouping for us.

const inr = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

const inr0 = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
})

export function formatMoney(value, { sign = false, decimals = true } = {}) {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const n = Number(value)
  const body = (decimals ? inr : inr0).format(Math.abs(n))
  const prefix = sign && n > 0 ? '+₹' : n < 0 ? '−₹' : '₹'
  return `${prefix}${body}`
}

export function formatPct(p) {
  if (p === null || p === undefined || Number.isNaN(p)) return '—'
  return `${(Number(p) * 100).toFixed(1)}%`
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// Parse an ISO date (YYYY-MM-DD or full datetime) into parts without timezone drift.
function parts(iso) {
  if (!iso) return null
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (!m) return null
  return { y: Number(m[1]), mo: Number(m[2]), d: Number(m[3]) }
}

// DD/MM/YYYY — the tool's canonical, day-first Indian convention.
export function formatDateNumeric(iso) {
  const p = parts(iso)
  if (!p) return '—'
  return `${String(p.d).padStart(2, '0')}/${String(p.mo).padStart(2, '0')}/${p.y}`
}

// 05 Apr 2025 — friendlier form for headers.
export function formatDateLong(iso) {
  const p = parts(iso)
  if (!p) return '—'
  return `${String(p.d).padStart(2, '0')} ${MONTHS[p.mo - 1]} ${p.y}`
}

export function maskAccount(no) {
  if (!no) return null
  const digits = String(no).replace(/\s+/g, '')
  if (digits.length <= 4) return digits
  return `${'•'.repeat(Math.min(8, digits.length - 4))} ${digits.slice(-4)}`
}

export function fileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
