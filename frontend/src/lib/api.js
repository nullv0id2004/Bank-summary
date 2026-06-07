// Thin API client. All paths are relative — the Vite dev server proxies /api to
// the FastAPI backend, and the production build is served same-origin by it.

async function asError(res) {
  let detail = `Request failed (${res.status})`
  try {
    const body = await res.json()
    if (body && body.detail) detail = body.detail
  } catch {
    /* non-JSON error body */
  }
  return new Error(detail)
}

export async function getHealth() {
  const res = await fetch('/api/health')
  if (!res.ok) throw await asError(res)
  return res.json()
}

export async function createJob(file, options) {
  const form = new FormData()
  form.append('file', file)
  form.append('json_out', String(options.jsonOut ?? true))
  if (options.password) form.append('password', options.password)
  if (options.batch) form.append('batch', 'true')
  if (options.reviewThreshold) form.append('review_threshold', options.reviewThreshold)
  if (options.dateOrder) form.append('date_order', options.dateOrder)
  if (options.model) form.append('model', options.model)

  const res = await fetch('/api/jobs', { method: 'POST', body: form })
  if (!res.ok) throw await asError(res)
  return res.json()
}

export async function createSampleJob() {
  const res = await fetch('/api/sample', { method: 'POST' })
  if (!res.ok) throw await asError(res)
  return res.json()
}

export async function getJob(id) {
  const res = await fetch(`/api/jobs/${id}`)
  if (!res.ok) throw await asError(res)
  return res.json()
}

export function downloadUrl(id, fmt) {
  return `/api/jobs/${id}/download/${fmt}`
}
