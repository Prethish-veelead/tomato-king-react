import axios from 'axios'

const BASE = '/api'

export const api = axios.create({
  baseURL: BASE,
  timeout: 120_000,
})

/** Upload files and start extraction. Returns { job_id } */
export async function startExtraction(files, forceAiPages = []) {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  if (forceAiPages.length) {
    form.append('force_ai_pages', forceAiPages.join(','))
  }
  const { data } = await api.post('/extract', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/** Preview page quality before extraction. Returns per-page quality scores. */
export async function previewQuality(files) {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  const { data } = await api.post('/preview-quality', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/** Poll job status. Returns { status, progress, step, error } */
export async function getStatus(jobId) {
  const { data } = await api.get(`/status/${jobId}`)
  return data
}

/** Get extraction results. Returns { invoices } */
export async function getResults(jobId) {
  const { data } = await api.get(`/results/${jobId}`)
  return data
}

/** Returns download URL for Excel */
export function getDownloadUrl(jobId) {
  return `${BASE}/download/${jobId}`
}

/** Health check */
export async function checkHealth() {
  try {
    const { data } = await api.get('/health')
    return data.status === 'ok'
  } catch {
    return false
  }
}
