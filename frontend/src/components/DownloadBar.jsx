import { Download, FileSpreadsheet, RotateCcw, CheckCircle2 } from 'lucide-react'
import { getDownloadUrl } from '../api/client'

export function DownloadBar({ jobId, invoices, onReset }) {
  const totalLines = invoices.reduce((s, inv) => s + (inv.line_items?.length ?? 0), 0)
  const withSig    = invoices.filter((inv) => inv.has_signature).length
  const withAi     = invoices.filter((inv) => (inv.pages_processed_by_ai?.length ?? 0) > 0 || inv.page_meta?.some((p) => p.ai_used)).length

  return (
    <div className="card px-5 py-4 flex flex-wrap items-center gap-4 animate-slide-up"
      style={{ border: '1px solid rgba(74,222,128,0.15)', background: 'rgba(74,222,128,0.04)' }}>

      {/* Status */}
      <div className="flex items-center gap-2">
        <CheckCircle2 size={16} style={{ color: '#4ade80' }} />
        <span className="font-medium text-sm" style={{ color: '#4ade80' }}>Extraction Complete</span>
      </div>

      {/* Stats */}
      <div className="flex items-center gap-4 flex-1">
        <Stat label="Invoices"   value={invoices.length} />
        <Stat label="Line Items" value={totalLines} />
        <Stat label="Signatures" value={withSig} />
        {withAi > 0 && <Stat label="AI-Assisted" value={withAi} amber />}
      </div>

      {/* Actions */}
      <div className="flex items-center gap-2">
        <button onClick={onReset} className="btn-ghost text-xs">
          <RotateCcw size={13} />
          New Extraction
        </button>

        <a
          href={getDownloadUrl(jobId)}
          download="TomatoKing_Extracted.xlsx"
          className="btn-primary"
        >
          <FileSpreadsheet size={15} />
          Download Excel
          <Download size={13} />
        </a>
      </div>
    </div>
  )
}

function Stat({ label, value, amber }) {
  return (
    <div className="text-center">
      <p className="font-mono text-base font-semibold leading-none"
        style={{ color: amber ? '#fbbf24' : 'var(--text-primary)' }}>{value}</p>
      <p className="font-mono text-[10px] mt-0.5 uppercase tracking-wider"
        style={{ color: 'var(--text-dim)' }}>{label}</p>
    </div>
  )
}
