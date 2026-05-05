import { useState } from 'react'
import { ArrowLeft, Layers, Info } from 'lucide-react'

export function CompareView({ invoices, onBack }) {
  const [selectedIdx, setSelectedIdx] = useState(0)
  const invoice = invoices?.[selectedIdx]

  return (
    <div className="flex flex-col h-full gap-0">
      {/* Sub-header */}
      <div className="flex items-center gap-3 px-8 py-3 border-b"
        style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-secondary)' }}>
        <button onClick={onBack} className="btn-ghost text-xs px-2 py-1.5">
          <ArrowLeft size={13} /> Extract
        </button>
        <Layers size={14} style={{ color: 'var(--text-dim)' }} />
        <span className="text-sm font-medium" style={{ color: 'var(--text-muted)' }}>Comparison View</span>

        {/* Invoice picker */}
        <select
          value={selectedIdx}
          onChange={(e) => setSelectedIdx(Number(e.target.value))}
          className="ml-auto rounded-lg px-3 py-1.5 text-sm font-mono border outline-none"
          style={{
            background: 'var(--bg-card)',
            color: 'var(--text-primary)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          {invoices.map((inv, i) => (
            <option key={i} value={i}>
              #{inv.invoice_number || inv.receipt_number || `Invoice ${i + 1}`} · {inv.doc_type}
            </option>
          ))}
        </select>
      </div>

      {/* Split panel */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left: source page indicator */}
        <div className="w-1/2 border-r flex flex-col" style={{ borderColor: 'var(--border-subtle)' }}>
          <div className="px-5 py-3 border-b flex items-center gap-2"
            style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-card)' }}>
            <span className="font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--text-dim)' }}>
              Original Pages
            </span>
            <span className="tag-muted">{invoice?.page_count ?? 0} pages</span>
          </div>
          <div className="flex-1 overflow-y-auto p-6 flex flex-col gap-4">
            {invoice?.page_meta?.map((p, i) => (
              <div key={i} className="card p-4 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-12 rounded flex items-center justify-center font-mono text-lg font-bold"
                    style={{ background: 'var(--bg-hover)', color: 'var(--tomato)' }}>
                    {p.session_page_num ?? p.page_num}
                  </div>
                  <div>
                    <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                      Page {p.session_page_num ?? p.page_num}
                    </p>
                    <p className="font-mono text-xs" style={{ color: 'var(--text-dim)' }}>
                      {p.source_pdf ? p.source_pdf.split(/[/\\]/).pop() : 'Unknown source'}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {p.avg_confidence != null && (
                    <span className={
                      p.avg_confidence >= 80 ? 'tag-green'
                    : p.avg_confidence >= 55 ? 'tag-amber'
                    : 'tag-red'
                    }>
                      OCR {p.avg_confidence.toFixed(0)}%
                    </span>
                  )}
                  {p.quality_label && <span className={p.quality_label === 'Clear' ? 'tag-green' : p.quality_label === 'Moderate' ? 'tag-amber' : 'tag-red'}>{p.quality_label}</span>}
                  {p.ai_used && <span className="tag-blue">AI</span>}
                </div>
              </div>
            )) ?? (
              <div className="text-center py-12">
                <Info size={24} style={{ color: 'var(--text-dim)', margin: '0 auto 8px' }} />
                <p className="text-sm" style={{ color: 'var(--text-dim)' }}>
                  Page images are not stored. Rerun with image caching enabled.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Right: extracted data */}
        <div className="w-1/2 flex flex-col overflow-hidden">
          <div className="px-5 py-3 border-b flex items-center gap-2"
            style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-card)' }}>
            <span className="font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--text-dim)' }}>
              Extracted Data
            </span>
            <span className="tag-blue">{invoice?.doc_type}</span>
          </div>
          <div className="flex-1 overflow-y-auto p-6">
            {invoice ? (
              <div className="flex flex-col gap-5">
                {/* Key fields */}
                <div className="grid grid-cols-2 gap-3">
                  {[
                    ['Invoice #',   invoice.invoice_number || invoice.receipt_number],
                    ['Date',        invoice.date || invoice.receipt_date],
                    ['Customer',    invoice.customer_id || invoice.vendor_id],
                    ['PO Number',   invoice.po_number],
                    ['Total Due',   invoice.total_due != null ? `$${Number(invoice.total_due).toFixed(2)}` : null],
                    ['Signature',   invoice.has_signature ? '✓ Found' : 'Not detected'],
                  ].filter(([, v]) => v).map(([k, v]) => (
                    <div key={k} className="rounded-lg px-3 py-2.5"
                      style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)' }}>
                      <p className="font-mono text-[10px] uppercase tracking-wider mb-0.5" style={{ color: 'var(--text-dim)' }}>{k}</p>
                      <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{v}</p>
                    </div>
                  ))}
                </div>

                {/* Line item count */}
                <div className="rounded-lg px-4 py-3"
                  style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)' }}>
                  <p className="font-mono text-[10px] uppercase tracking-wider mb-1" style={{ color: 'var(--text-dim)' }}>
                    Line Items
                  </p>
                  <p className="font-mono text-2xl font-bold" style={{ color: 'var(--tomato)' }}>
                    {invoice.line_items?.length ?? 0}
                  </p>
                  {invoice.line_items?.filter((r) => r.voided).length > 0 && (
                    <p className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
                      {invoice.line_items.filter((r) => r.voided).length} voided
                    </p>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-sm text-center py-12" style={{ color: 'var(--text-dim)' }}>
                Select an invoice to compare
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
