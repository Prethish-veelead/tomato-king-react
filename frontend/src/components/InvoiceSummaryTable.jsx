import { FileText, CheckCircle2, XCircle, AlertCircle, PenLine } from 'lucide-react'
import clsx from 'clsx'

function ConfidenceBadge({ value }) {
  if (value == null) return <span className="tag-muted">—</span>
  if (value >= 80) return <span className="tag-green">{value.toFixed(0)}%</span>
  if (value >= 55) return <span className="tag-amber">{value.toFixed(0)}%</span>
  return <span className="tag-red">{value.toFixed(0)}%</span>
}

function MatchBadge({ printed, calculated }) {
  if (printed == null || calculated == null) return <span className="tag-muted">N/A</span>
  const diff = Math.abs(printed - calculated)
  if (diff < 0.01) return <span className="tag-green">✓ Match</span>
  return <span className="tag-amber">Δ {diff.toFixed(2)}</span>
}

export function InvoiceSummaryTable({ invoices, onSelect, selectedId }) {
  if (!invoices?.length) return null

  return (
    <div className="card overflow-hidden animate-slide-up">
      <div className="px-5 py-4 flex items-center justify-between border-b" style={{ borderColor: 'var(--border-subtle)' }}>
        <h2 className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
          Extracted Invoices
          <span className="ml-2 font-mono text-xs px-1.5 py-0.5 rounded" style={{ background: 'var(--bg-hover)', color: 'var(--text-muted)' }}>
            {invoices.length}
          </span>
        </h2>
        <span className="font-mono text-[11px]" style={{ color: 'var(--text-dim)' }}>Click a row to inspect</span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full data-table">
          <thead>
            <tr>
              <th className="text-left">Invoice #</th>
              <th className="text-left">Type</th>
              <th className="text-left">Date</th>
              <th className="text-left">Customer</th>
              <th className="text-right">Printed Total</th>
              <th className="text-right">Calc Total</th>
              <th className="text-center">Match</th>
              <th className="text-center">Sig</th>
              <th className="text-center">Pages</th>
              <th className="text-center">Lines</th>
              <th className="text-center">AI</th>
            </tr>
          </thead>
          <tbody>
            {invoices.map((inv, idx) => {
              const isSelected = selectedId === idx
              return (
                <tr
                  key={idx}
                  onClick={() => onSelect(isSelected ? null : idx)}
                  className="cursor-pointer transition-colors duration-100"
                  style={{
                    background: isSelected ? 'rgba(232,64,64,0.07)' : undefined,
                    borderLeft: isSelected ? '2px solid var(--tomato)' : '2px solid transparent',
                  }}
                  onMouseEnter={(e) => { if (!isSelected) e.currentTarget.style.background = 'var(--bg-hover)' }}
                  onMouseLeave={(e) => { if (!isSelected) e.currentTarget.style.background = '' }}
                >
                  <td className="font-mono font-medium" style={{ color: 'var(--tomato)' }}>
                    {inv.invoice_number || inv.receipt_number || '—'}
                  </td>
                  <td>
                    <span className={clsx('tag', inv.doc_type === 'TK Fresh' ? 'tag-blue' : 'tag-muted')}>
                      {inv.doc_type || 'Unknown'}
                    </span>
                  </td>
                  <td className="font-mono text-xs" style={{ color: 'var(--text-muted)' }}>
                    {inv.date || inv.receipt_date || '—'}
                  </td>
                  <td className="max-w-[160px] truncate" style={{ color: 'var(--text-muted)' }}>
                    {inv.customer_id || inv.vendor || '—'}
                  </td>
                  <td className="text-right font-mono">
                    {inv.total_due != null ? `$${Number(inv.total_due).toFixed(2)}` : '—'}
                  </td>
                  <td className="text-right font-mono">
                    {inv.calculated_total != null ? `$${Number(inv.calculated_total).toFixed(2)}` : '—'}
                  </td>
                  <td className="text-center">
                    <MatchBadge printed={inv.total_due} calculated={inv.calculated_total} />
                  </td>
                  <td className="text-center">
                    {inv.has_signature
                      ? <PenLine size={13} style={{ color: '#4ade80', margin: 'auto' }} />
                      : <span style={{ color: 'var(--text-dim)' }}>—</span>}
                  </td>
                  <td className="text-center font-mono text-xs" style={{ color: 'var(--text-muted)' }}>
                    {inv.page_count ?? '—'}
                  </td>
                  <td className="text-center font-mono text-xs" style={{ color: 'var(--text-muted)' }}>
                    {inv.line_items?.length ?? '—'}
                  </td>
                  <td className="text-center">
                    {inv.pages_processed_by_ai?.length > 0 || inv.page_meta?.some((p) => p.ai_used)
                      ? <span className="tag-amber">AI</span>
                      : <span style={{ color: 'var(--text-dim)' }}>—</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
