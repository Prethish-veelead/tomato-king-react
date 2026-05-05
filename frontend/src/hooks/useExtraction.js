import { useState, useRef, useCallback } from 'react'
import { startExtraction, getStatus, getResults } from '../api/client'

export const STEPS = {
  IDLE:      'idle',
  UPLOADING: 'uploading',
  RUNNING:   'running',
  DONE:      'done',
  ERROR:     'error',
}

const POLL_INTERVAL_MS = 1200

export function useExtraction() {
  const [state, setState] = useState({
    step:      STEPS.IDLE,
    progress:  0,
    stepLabel: '',
    jobId:     null,
    invoices:  [],
    error:     null,
  })

  const pollRef = useRef(null)

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const extract = useCallback(async (files, forceAiPages = []) => {
    setState({ step: STEPS.UPLOADING, progress: 2, stepLabel: 'Uploading files…', jobId: null, invoices: [], error: null })
    stopPolling()

    try {
      const { job_id } = await startExtraction(files, forceAiPages)

      setState((s) => ({ ...s, step: STEPS.RUNNING, jobId: job_id, progress: 8, stepLabel: 'Starting pipeline…' }))

      // Poll for status
      pollRef.current = setInterval(async () => {
        try {
          const status = await getStatus(job_id)

          if (status.status === 'done') {
            stopPolling()
            const { invoices } = await getResults(job_id)
            setState({
              step:      STEPS.DONE,
              progress:  100,
              stepLabel: 'Complete',
              jobId:     job_id,
              invoices,
              error:     null,
            })
          } else if (status.status === 'error') {
            stopPolling()
            setState((s) => ({
              ...s,
              step:      STEPS.ERROR,
              error:     status.error || 'Extraction failed',
              stepLabel: 'Error',
            }))
          } else {
            setState((s) => ({
              ...s,
              progress:  status.progress ?? s.progress,
              stepLabel: status.step ?? s.stepLabel,
            }))
          }
        } catch (err) {
          stopPolling()
          setState((s) => ({ ...s, step: STEPS.ERROR, error: err.message }))
        }
      }, POLL_INTERVAL_MS)
    } catch (err) {
      setState((s) => ({ ...s, step: STEPS.ERROR, error: err.message }))
    }
  }, [stopPolling])

  const reset = useCallback(() => {
    stopPolling()
    setState({ step: STEPS.IDLE, progress: 0, stepLabel: '', jobId: null, invoices: [], error: null })
  }, [stopPolling])

  return { ...state, extract, reset }
}
