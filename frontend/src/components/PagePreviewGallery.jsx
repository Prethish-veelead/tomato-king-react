import { useEffect, useMemo, useRef, useState } from 'react'
import { CheckCircle2, ChevronLeft, ChevronRight, FileText, Monitor, Sparkles } from 'lucide-react'
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import pdfWorkerSrc from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = pdfWorkerSrc

function qualityTone(label) {
  if (label === 'Clear') return 'tag-green'
  if (label === 'Moderate') return 'tag-amber'
  return 'tag-red'
}

function PdfThumb({ file, pageNum }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    let cancelled = false

    async function render() {
      const canvas = canvasRef.current
      if (!canvas || !file) return

      const data = await file.arrayBuffer()
      const pdf = await getDocument({ data }).promise
      const page = await pdf.getPage(pageNum)
      // Render thumbnails at a higher native resolution so text stays readable.
      const viewport = page.getViewport({ scale: 0.72 })
      const ctx = canvas.getContext('2d')

      canvas.width = Math.floor(viewport.width)
      canvas.height = Math.floor(viewport.height)
      canvas.style.width = '100%'
      canvas.style.height = 'auto'
      await page.render({ canvasContext: ctx, viewport }).promise
      if (!cancelled) {
        canvas.dataset.ready = 'true'
      }
      pdf.destroy()
    }

    render().catch(() => {})
    return () => {
      cancelled = true
    }
  }, [file, pageNum])

  return <canvas ref={canvasRef} className="w-full h-auto block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)]" />
}

function ImageThumb({ file }) {
  const [src, setSrc] = useState('')

  useEffect(() => {
    const url = URL.createObjectURL(file)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  if (!src) return null
  return <img src={src} alt={file.name} className="w-full h-auto rounded-lg border border-[var(--border-subtle)] object-contain bg-[var(--bg-secondary)]" />
}

function TogglePill({ value, active, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border transition-all duration-150"
      style={{
        borderColor: active ? 'var(--tomato)' : 'var(--border-subtle)',
        background: active ? 'rgba(232,64,64,0.13)' : 'var(--bg-secondary)',
        color: active ? 'white' : 'var(--text-muted)',
      }}
    >
      {value === 'ai' ? <Sparkles size={12} /> : <Monitor size={12} />}
      {value === 'ai' ? 'Send to AI' : 'OCR'}
    </button>
  )
}

export function PagePreviewGallery({
  pages,
  files,
  pageModes,
  onTogglePage,
  onProcess,
  onReset,
  loading,
}) {
  const stats = useMemo(() => {
    return pages.reduce(
      (acc, page) => {
        acc[page.quality_label || 'Low'] += 1
        return acc
      },
      { Clear: 0, Moderate: 0, Low: 0 },
    )
  }, [pages])

  const selectedAiPages = pages.filter((p) => pageModes[p.session_page_num] === 'ai')

  if (!pages?.length) return null

  const fileByName = new Map((files || []).map((file) => [file.name, file]))

  return (
    <div className="card p-5 flex flex-col gap-5 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
            Review Pages Before Processing
          </h2>
          <p className="text-xs mt-1" style={{ color: 'var(--text-dim)' }}>
            Auto-select low quality pages for AI, then override any page manually.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <span className="tag-green">Clear {stats.Clear}</span>
          <span className="tag-amber">Moderate {stats.Moderate}</span>
          <span className="tag-red">Low {stats.Low}</span>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {pages.map((page) => {
          const file = fileByName.get(page.file_name)
          const isPdf = file?.type === 'application/pdf'
          const mode = pageModes[page.session_page_num] || 'ocr'

          return (
            <div
              key={page.session_page_num}
              className="rounded-2xl border overflow-hidden"
              style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-secondary)' }}
            >
              <div className="p-3 border-b flex items-center justify-between" style={{ borderColor: 'var(--border-subtle)' }}>
                <div>
                  <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                    {page.file_name || 'Upload'}
                  </p>
                  <p className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-dim)' }}>
                    Session Page {page.session_page_num}
                  </p>
                </div>
                <span className={qualityTone(page.quality_label)}>
                  {page.quality_label || 'Low'}
                </span>
              </div>

              <div className="p-3">
                <div className="min-h-56 rounded-xl overflow-hidden bg-[var(--bg-primary)] border border-[var(--border-subtle)]">
                  {isPdf ? (
                    <PdfThumb file={file} pageNum={page.page_num} />
                  ) : file ? (
                    <ImageThumb file={file} />
                  ) : (
                    <div className="h-56 flex items-center justify-center text-sm" style={{ color: 'var(--text-dim)' }}>
                      <FileText size={14} className="mr-2" />
                      Preview unavailable
                    </div>
                  )}
                </div>

                <div className="mt-3 flex items-center gap-2">
                  <TogglePill
                    value="ocr"
                    active={mode === 'ocr'}
                    onClick={() => onTogglePage(page.session_page_num, 'ocr')}
                  />
                  <TogglePill
                    value="ai"
                    active={mode === 'ai'}
                    onClick={() => onTogglePage(page.session_page_num, 'ai')}
                  />
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        <button type="button" onClick={onReset} className="btn-ghost">
          <ChevronLeft size={14} />
          Choose different files
        </button>

        <button
          type="button"
          onClick={onProcess}
          disabled={loading}
          className="btn-primary"
        >
          <CheckCircle2 size={15} />
          Confirm & Process ({selectedAiPages.length} AI pages)
          <ChevronRight size={14} />
        </button>
      </div>
    </div>
  )
}
