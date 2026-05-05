import { useState } from 'react'
import { X, ChevronRight, Sparkles, BadgeInfo } from 'lucide-react'
import clsx from 'clsx'

function Field({ label, value, meta, highlightAi }) {
  if (value == null || value === '') return null
  const isAi = meta?.source === 'ai'

  return (
    <div
      className={clsx(
        'flex flex-col gap-1 rounded-lg px-3 py-2 border transition-colors',
        highlightAi && isAi ? 'border-blue-500/40 bg-blue-500/10' : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)]',
      )}
    >
      <div className="flex items-center gap-2">
        <span className="font-mono text-[10px] tracking-wider uppercase" style={{ color: 'var(--text-dim)' }}>
          {label}
        </span>
        {isAi && (
          <span className="tag-blue" title="This field was filled by AI - please verify">
            AI
          </span>
        )}
      </div>
      <span className="text-sm" style={{ color: 'var(--text-primary)' }} title={isAi ? 'This field was filled by AI - please verify' : undefined}>
        {value}
      </span>
    </div>
  )
}

function HeaderFieldGrid({ invoice, highlightAi }) {
  const meta = invoice.field_meta || {}
  const isTK = invoice.doc_type === 'TK Fresh'

  if (isTK) {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 p-4 rounded-lg"
        style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)' }}>
        <Field label="Invoice #" value={invoice.invoice_number} meta={meta.invoice_number} highlightAi={highlightAi} />
        <Field label="Date" value={invoice.date || invoice.invoice_date} meta={meta.invoice_date || meta.date} highlightAi={highlightAi} />
        <Field label="Customer ID" value={invoice.customer_id} meta={meta.customer_id} highlightAi={highlightAi} />
        <Field label="Salesman" value={invoice.salesman} meta={meta.salesman} highlightAi={highlightAi} />
        <Field label="Territory" value={invoice.territory} meta={meta.territory} highlightAi={highlightAi} />
        <Field label="PO Number" value={invoice.po_number} meta={meta.po_number} highlightAi={highlightAi} />
        <Field label="Terms" value={invoice.terms} meta={meta.terms} highlightAi={highlightAi} />
        <Field label="Delivery" value={invoice.delivery_slip} meta={meta.delivery_slip} highlightAi={highlightAi} />
        <Field label="Subtotal" value={invoice.subtotal != null ? `$${Number(invoice.subtotal).toFixed(2)}` : null} meta={meta.subtotal} highlightAi={highlightAi} />
        <Field label="HST/GST Number" value={invoice.hst_gst_number} meta={meta.hst_gst_number} highlightAi={highlightAi} />
        <Field label="Total Due" value={invoice.total_due != null ? `$${Number(invoice.total_due).toFixed(2)}` : null} meta={meta.total_due} highlightAi={highlightAi} />
        <Field label="Signature" value={invoice.has_signature ? '✓ Found' : 'Not detected'} meta={null} highlightAi={highlightAi} />
      </div>
    )
  }

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 p-4 rounded-lg"
      style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)' }}>
      <Field label="Receipt #" value={invoice.receipt_number} meta={meta.receipt_number} highlightAi={highlightAi} />
      <Field label="Date" value={invoice.receipt_date} meta={meta.receipt_date} highlightAi={highlightAi} />
      <Field label="PO Number" value={invoice.po_number} meta={meta.po_number} highlightAi={highlightAi} />
      <Field label="PO Date" value={invoice.po_date} meta={meta.po_date} highlightAi={highlightAi} />
      <Field label="Vendor ID" value={invoice.vendor_id} meta={meta.vendor_id} highlightAi={highlightAi} />
      <Field label="Vendor" value={invoice.vendor} meta={meta.vendor} highlightAi={highlightAi} />
      <Field label="Structure" value={invoice.unknown_structure ? 'Unknown structure' : 'Known structure'} meta={null} highlightAi={highlightAi} />
      <Field label="Confidence" value={invoice.structure_confidence != null ? `${Math.round(invoice.structure_confidence * 100)}%` : '—'} meta={null} highlightAi={highlightAi} />
    </div>
  )
}

function AIInfoBanner({ invoice }) {
  const pages = invoice.pages_processed_by_ai || []
  if (invoice.unknown_structure) {
    return (
      <div className="flex items-start gap-2 px-4 py-3 rounded-lg border mb-4"
        style={{ background: 'rgba(59,130,246,0.08)', borderColor: 'rgba(59,130,246,0.22)' }}>
        <BadgeInfo size={16} className="mt-0.5" style={{ color: '#60a5fa' }} />
        <p className="text-sm" style={{ color: 'var(--text-primary)' }}>
          New document structure detected. AI was used to process this invoice.
        </p>
      </div>
    )
  }

  if (pages.length > 0) {
    return (
      <div className="flex items-start gap-2 px-4 py-3 rounded-lg border mb-4"
        style={{ background: 'rgba(59,130,246,0.08)', borderColor: 'rgba(59,130,246,0.22)' }}>
        <Sparkles size={16} className="mt-0.5" style={{ color: '#60a5fa' }} />
        <p className="text-sm" style={{ color: 'var(--text-primary)' }}>
          This invoice has {invoice.page_count ?? invoice.page_meta?.length ?? 0} pages. AI processed pages {pages.join(', ')}.
          AI-filled fields are highlighted in blue.
        </p>
      </div>
    )
  }

  return (
    <div className="flex items-start gap-2 px-4 py-3 rounded-lg border mb-4"
      style={{ background: 'rgba(34,197,94,0.08)', borderColor: 'rgba(34,197,94,0.22)' }}>
      <BadgeInfo size={16} className="mt-0.5" style={{ color: '#4ade80' }} />
      <p className="text-sm" style={{ color: 'var(--text-primary)' }}>
        This invoice was fully processed by OCR.
      </p>
    </div>
  )
}

function MatchBanner({ invoice }) {
  const match = invoice.linked_invoice || invoice.linked_purchase_receipt || null
  if (!match?.linked) return null

  const matched = match.reconciliation_rows?.filter((row) => row.status === 'MATCH' || row.status === 'CLOSE MATCH').length ?? 0
  const missingInvoice = match.ordered_but_not_received?.length ?? 0
  const missingPr = match.missing_in_invoice?.length ?? 0

  return (
    <div className="flex items-start gap-2 px-4 py-3 rounded-lg border mb-4"
      style={{ background: 'rgba(249,115,22,0.08)', borderColor: 'rgba(249,115,22,0.22)' }}>
      <Sparkles size={16} className="mt-0.5" style={{ color: '#fb923c' }} />
      <div className="text-sm" style={{ color: 'var(--text-primary)' }}>
        <p className="font-medium">
          AI linked this document to {match.invoice_number || match.receipt_number || 'a counterpart'} with {match.confidence ?? 0}% confidence.
        </p>
        <p className="mt-1" style={{ color: 'var(--text-muted)' }}>
          {match.reason || 'AI comparison completed.'}
        </p>
        <p className="mt-1 font-mono text-xs" style={{ color: 'var(--text-dim)' }}>
          Matched rows: {matched} - Missing in invoice: {missingInvoice} - Missing in PR: {missingPr}
        </p>
      </div>
    </div>
  )
}

function formatQty(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0'
  if (Math.abs(num - Math.round(num)) < 1e-9) return `${Math.round(num)}`
  return num.toFixed(2).replace(/\.00$/, '')
}

function ReconciliationBlock({ invoice }) {
  const match = invoice.linked_invoice || invoice.linked_purchase_receipt || null
  const rows = match?.reconciliation_rows || []
  const totals = match?.totals || {}

  if (!match?.linked || !rows.length) return null

  const receiptLabel = invoice.receipt_number || match.receipt_number || invoice.invoice_number || 'Receipt'
  const invoiceLabel = invoice.invoice_number || match.invoice_number || 'Invoice'
  const dateLabel = invoice.date || invoice.invoice_date || invoice.receipt_date || match.invoice_date || match.receipt_date || 'Unknown'
  const confidence = match.confidence ?? 0

  return (
    <div className="rounded-lg border p-4" style={{ background: 'var(--bg-secondary)', borderColor: 'var(--border-subtle)' }}>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div>
          <p className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
            {invoiceLabel}  &lt;&gt;  {receiptLabel}
          </p>
          <p className="text-xs mt-1" style={{ color: 'var(--text-dim)' }}>
            Date: {dateLabel || '0'}  |  Match confidence: {confidence}%
          </p>
        </div>
        <span className={confidence >= 80 ? 'tag-green' : confidence >= 55 ? 'tag-amber' : 'tag-red'}>
          {confidence}%
        </span>
      </div>

      <div className="font-mono text-[10px] tracking-wider uppercase mb-2" style={{ color: 'var(--text-dim)' }}>
        Item Reconciliation
      </div>

      <div className="overflow-x-auto">
        <table className="w-full data-table">
          <thead>
            <tr>
              <th className="text-left">Item</th>
              <th className="text-right">Inv Qty</th>
              <th className="text-right">PR Qty</th>
              <th className="text-center">Unit</th>
              <th className="text-left">Status</th>
              <th className="text-left">Note</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, idx) => (
              <tr key={idx}>
                <td>
                  <div className="flex flex-col">
                    <span>{row.invoice_description || row.receipt_description || 'Unknown item'}</span>
                    {(row.invoice_code || row.receipt_item_no) && (
                      <span className="font-mono text-[10px]" style={{ color: 'var(--text-dim)' }}>
                        {row.invoice_code || row.receipt_item_no}
                      </span>
                    )}
                  </div>
                </td>
                <td className="text-right font-mono">{formatQty(row.invoice_qty)}</td>
                <td className="text-right font-mono">{formatQty(row.pr_qty)}</td>
                <td className="text-center font-mono">{row.unit || ' '}</td>
                <td>
                  <span className={row.status === 'MATCH' ? 'tag-green' : row.status === 'CLOSE MATCH' || row.status === 'PARTIAL' ? 'tag-amber' : 'tag-red'}>
                    {row.status || 'MATCH'}
                  </span>
                </td>
                <td className="text-xs" style={{ color: 'var(--text-muted)' }}>
                  {row.conversion_note || (row.status === 'NOT RECEIVED' ? 'ordered but not received' : '')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 pt-4 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
        <p className="font-mono text-[10px] tracking-wider uppercase mb-2" style={{ color: 'var(--text-dim)' }}>
          Total Check
        </p>
        <div className="grid gap-2 text-sm sm:grid-cols-3">
          <div className="rounded-lg px-3 py-2" style={{ background: 'var(--bg-primary)', border: '1px solid var(--border-subtle)' }}>
            <p className="text-xs" style={{ color: 'var(--text-dim)' }}>Invoice Total Qty</p>
            <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>
              {formatQty(totals.invoice_total_qty)} {totals.unit || ''}
            </p>
          </div>
          <div className="rounded-lg px-3 py-2" style={{ background: 'var(--bg-primary)', border: '1px solid var(--border-subtle)' }}>
            <p className="text-xs" style={{ color: 'var(--text-dim)' }}>PR Total Qty</p>
            <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>
              {formatQty(totals.pr_total_qty)} {totals.unit || ''}
              <span className="ml-2 text-xs" style={{ color: 'var(--text-dim)' }}>(normalized)</span>
            </p>
          </div>
          <div className="rounded-lg px-3 py-2" style={{ background: 'var(--bg-primary)', border: '1px solid var(--border-subtle)' }}>
            <p className="text-xs" style={{ color: 'var(--text-dim)' }}>Status</p>
            <p className={totals.status === 'MATCH' ? 'tag-green inline-flex' : 'tag-amber inline-flex'}>
              {totals.status || 'MISMATCH'}
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}

function TKFreshItems({ items }) {
  if (!items?.length) return <p className="text-sm" style={{ color: 'var(--text-dim)' }}>No line items</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full data-table">
        <thead>
          <tr>
            <th className="text-left">Code</th>
            <th className="text-left">Description</th>
            <th className="text-left">Brand</th>
            <th className="text-center">Pack</th>
            <th className="text-right">Qty Ord</th>
            <th className="text-right">Qty Shp</th>
            <th className="text-right">Unit Price</th>
            <th className="text-right">Total</th>
            <th className="text-center">Flags</th>
          </tr>
        </thead>
        <tbody>
          {items.map((row, i) => (
            <tr key={i} className={row.voided === 'Yes' ? 'row-voided' : row.ai_filled ? 'row-ai' : ''}>
              <td className="font-mono text-xs" style={{ color: 'var(--tomato)' }}>{row.item_code || '—'}</td>
              <td className="max-w-[200px]">
                {row.description || '—'}
                {row.ai_filled && <span className="ml-2 tag-blue">AI</span>}
              </td>
              <td className="text-xs" style={{ color: 'var(--text-muted)' }}>{row.brand || '—'}</td>
              <td className="text-center font-mono text-xs">{row.pack || '—'}</td>
              <td className="text-right font-mono text-xs">{row.qty_ordered ?? '—'}</td>
              <td className="text-right font-mono text-xs">{row.qty_shipped ?? '—'}</td>
              <td className="text-right font-mono text-xs">
                {row.unit_price != null ? `$${Number(row.unit_price).toFixed(2)}` : '—'}
              </td>
              <td className="text-right font-mono text-xs font-medium">
                {row.total != null ? `$${Number(row.total).toFixed(2)}` : '—'}
              </td>
              <td className="text-center">
                {row.voided === 'Yes' && <span className="tag-red">VOID</span>}
                {row.ai_filled && row.voided !== 'Yes' && <span className="tag-amber">AI</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PRItems({ items }) {
  if (!items?.length) return <p className="text-sm" style={{ color: 'var(--text-dim)' }}>No line items</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full data-table">
        <thead>
          <tr>
            <th className="text-left">Item No</th>
            <th className="text-left">Description</th>
            <th className="text-center">Unit</th>
            <th className="text-right">Ordered</th>
            <th className="text-right">Received</th>
            <th className="text-right">Back-Ord</th>
          </tr>
        </thead>
        <tbody>
          {items.map((row, i) => (
            <tr key={i} className={row.ai_filled ? 'row-ai' : ''}>
              <td className="font-mono text-xs" style={{ color: 'var(--tomato)' }}>{row.item_no || '—'}</td>
              <td>
                {row.description || '—'}
                {row.ai_filled && <span className="ml-2 tag-blue">AI</span>}
              </td>
              <td className="text-center font-mono text-xs">{row.unit || '—'}</td>
              <td className="text-right font-mono text-xs">{row.ordered ?? '—'}</td>
              <td className="text-right font-mono text-xs">{row.received ?? '—'}</td>
              <td className="text-right font-mono text-xs">{row.back_ordered ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function InvoiceDetail({ invoice, onClose }) {
  const [highlightAi, setHighlightAi] = useState(true)
  if (!invoice) return null
  const isTK = invoice.doc_type === 'TK Fresh'

  return (
    <div className="card animate-slide-up flex flex-col gap-0 overflow-hidden">
      <div className="flex items-center justify-between px-5 py-4 border-b"
        style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-secondary)' }}>
        <div className="flex items-center gap-3">
          <ChevronRight size={14} style={{ color: 'var(--text-dim)' }} />
          <h3 className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
            {isTK ? 'TK Fresh Invoice' : 'Purchase Receipt'}
            <span className="ml-2 font-mono" style={{ color: 'var(--tomato)' }}>
              #{invoice.invoice_number || invoice.receipt_number || '—'}
            </span>
          </h3>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setHighlightAi((v) => !v)}
            className="btn-ghost px-2 py-1.5 text-xs"
          >
            {highlightAi ? 'AI Highlights On' : 'AI Highlights Off'}
          </button>
          <button onClick={onClose} className="btn-ghost px-2 py-1.5">
            <X size={14} />
          </button>
        </div>
      </div>

      <div className="p-5 flex flex-col gap-5">
        <AIInfoBanner invoice={invoice} />
        <MatchBanner invoice={invoice} />
        <ReconciliationBlock invoice={invoice} />

        <HeaderFieldGrid invoice={invoice} highlightAi={highlightAi} />

        <div>
          <p className="font-mono text-[10px] tracking-wider uppercase mb-3" style={{ color: 'var(--text-dim)' }}>
            Line Items · {invoice.line_items?.length ?? 0} rows
          </p>
          {isTK
            ? <TKFreshItems items={invoice.line_items} />
            : <PRItems items={invoice.line_items} />}
        </div>

        {invoice.page_meta?.length > 0 && (
          <div>
            <p className="font-mono text-[10px] tracking-wider uppercase mb-3" style={{ color: 'var(--text-dim)' }}>
              Source Pages
            </p>
            <div className="flex flex-wrap gap-2">
              {invoice.page_meta.map((p, i) => (
                <div key={i} className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs"
                  style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)' }}>
                  <span className="font-mono" style={{ color: 'var(--text-muted)' }}>
                    p{p.session_page_num ?? p.page_num}
                  </span>
                  <span className={p.quality_label === 'Clear' ? 'tag-green' : p.quality_label === 'Moderate' ? 'tag-amber' : 'tag-red'}>
                    {p.quality_label || 'Low'}
                  </span>
                  {p.ai_used && <span className="tag-blue">AI</span>}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
