import { CheckCircle2, Circle, Loader2, AlertCircle } from 'lucide-react'
import clsx from 'clsx'
import { STEPS } from '../hooks/useExtraction'

const PIPELINE_STEPS = [
  { key: 'upload',    label: 'Upload',           threshold: 5  },
  { key: 'ocr',       label: 'OCR Processing',   threshold: 15 },
  { key: 'parse',     label: 'Invoice Parsing',  threshold: 40 },
  { key: 'signature', label: 'Signature Detect', threshold: 70 },
  { key: 'excel',     label: 'Excel Export',     threshold: 85 },
  { key: 'done',      label: 'Complete',         threshold: 100 },
]

function stepStatus(progress, threshold, nextThreshold) {
  if (progress >= (nextThreshold ?? 101)) return 'done'
  if (progress >= threshold)              return 'active'
  return 'pending'
}

export function ProgressPanel({ step, progress, stepLabel, error }) {
  const isError = step === STEPS.ERROR

  return (
    <div className="card p-6 animate-slide-up flex flex-col gap-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
          Extraction Pipeline
        </h3>
        <span className="font-mono text-xs" style={{ color: isError ? '#f87171' : 'var(--tomato)' }}>
          {isError ? 'ERROR' : `${progress}%`}
        </span>
      </div>

      {/* Progress bar */}
      <div className="h-1 rounded-full overflow-hidden" style={{ background: 'var(--bg-hover)' }}>
        <div
          className="h-full rounded-full progress-bar-fill"
          style={{ width: `${isError ? 100 : progress}%`, background: isError ? '#ef4444' : undefined }}
        />
      </div>

      {/* Step pills */}
      <div className="flex flex-col gap-3">
        {PIPELINE_STEPS.map((s, i) => {
          const next = PIPELINE_STEPS[i + 1]
          const status = isError ? 'pending' : stepStatus(progress, s.threshold, next?.threshold)
          return (
            <div key={s.key} className="flex items-center gap-3">
              <div className="flex-shrink-0 w-5 flex items-center justify-center">
                {status === 'done'   && <CheckCircle2 size={16} style={{ color: '#4ade80' }} />}
                {status === 'active' && <Loader2 size={16} className="animate-spin" style={{ color: 'var(--tomato)' }} />}
                {status === 'pending'&& <Circle size={16} style={{ color: 'var(--text-dim)' }} />}
              </div>
              <span className={clsx(
                'text-sm transition-colors duration-200',
                status === 'done'    && 'line-through',
                status === 'active'  && 'font-medium',
              )} style={{
                color: status === 'done' ? 'var(--text-dim)'
                     : status === 'active' ? 'var(--text-primary)'
                     : 'var(--text-dim)',
              }}>
                {s.label}
              </span>
            </div>
          )
        })}
      </div>

      {/* Current step label */}
      {!isError && stepLabel && (
        <div className="px-3 py-2 rounded-lg font-mono text-xs" style={{ background: 'var(--bg-secondary)', color: 'var(--text-muted)' }}>
          ▶ {stepLabel}
        </div>
      )}

      {/* Error message */}
      {isError && error && (
        <div className="flex items-start gap-2 px-3 py-2.5 rounded-lg" style={{ background: 'rgba(239,68,68,0.08)', border: '1px solid rgba(239,68,68,0.2)' }}>
          <AlertCircle size={14} className="mt-0.5 flex-shrink-0 text-red-400" />
          <p className="text-xs font-mono text-red-400">{error}</p>
        </div>
      )}
    </div>
  )
}
