import { useEffect, useState } from 'react'
import { Header } from './components/Header'
import { DropZone } from './components/DropZone'
import { PagePreviewGallery } from './components/PagePreviewGallery'
import { ProgressPanel } from './components/ProgressPanel'
import { InvoiceSummaryTable } from './components/InvoiceSummaryTable'
import { InvoiceDetail } from './components/InvoiceDetail'
import { DownloadBar } from './components/DownloadBar'
import { CompareView } from './components/CompareView'
import { useExtraction, STEPS } from './hooks/useExtraction'
import { checkHealth, previewQuality } from './api/client'
import { ServerCrash, Wifi } from 'lucide-react'

function BackendBanner({ status }) {
  if (status === 'ok') return null
  if (status === 'checking') {
    return (
      <div
        className="px-8 py-2 text-xs font-mono flex items-center gap-2 animate-pulse"
        style={{ background: 'rgba(245,158,11,0.08)', color: '#fbbf24', borderBottom: '1px solid rgba(245,158,11,0.15)' }}
      >
        <Wifi size={12} /> Checking backend…
      </div>
    )
  }
  return (
    <div
      className="px-8 py-2 text-xs font-mono flex items-center gap-2"
      style={{ background: 'rgba(239,68,68,0.1)', color: '#f87171', borderBottom: '1px solid rgba(239,68,68,0.2)' }}
    >
      <ServerCrash size={12} />
      Backend not reachable — start the FastAPI server: <code className="ml-1">uvicorn main:app --reload</code>
    </div>
  )
}

function initialPageModes(pages) {
  const modes = {}
  pages.forEach((page) => {
    modes[page.session_page_num] = page.quality_label === 'Low' || (page.avg_confidence ?? 100) < 55 ? 'ai' : 'ocr'
  })
  return modes
}

export default function App() {
  const [view, setView] = useState('extract')
  const [selectedInvoice, setSelectedInvoice] = useState(null)
  const [backendStatus, setBackendStatus] = useState('checking')
  const [draftFiles, setDraftFiles] = useState([])
  const [previewPages, setPreviewPages] = useState([])
  const [pageModes, setPageModes] = useState({})
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState(null)

  const { step, progress, stepLabel, jobId, invoices, error, extract, reset } = useExtraction()

  useEffect(() => {
    checkHealth().then((ok) => setBackendStatus(ok ? 'ok' : 'error'))
  }, [])

  useEffect(() => {
    if (step === STEPS.IDLE || step === STEPS.UPLOADING) setSelectedInvoice(null)
  }, [step])

  useEffect(() => {
    if (step !== STEPS.DONE && view === 'compare') setView('extract')
  }, [step, view])

  const handleReset = () => {
    reset()
    setView('extract')
    setSelectedInvoice(null)
    setDraftFiles([])
    setPreviewPages([])
    setPageModes({})
    setPreviewLoading(false)
    setPreviewError(null)
  }

  const handlePreview = async (files) => {
    setDraftFiles(files)
    setPreviewLoading(true)
    setPreviewError(null)
    try {
      const { pages } = await previewQuality(files)
      const nextPages = pages || []
      setPreviewPages(nextPages)
      setPageModes(initialPageModes(nextPages))
    } catch (err) {
      setPreviewError(err.message || 'Preview failed')
      setPreviewPages([])
      setPageModes({})
    } finally {
      setPreviewLoading(false)
    }
  }

  const handleTogglePage = (sessionPageNum, mode) => {
    setPageModes((prev) => ({ ...prev, [sessionPageNum]: mode }))
  }

  const handleProcess = () => {
    const forceAiPages = previewPages
      .filter((page) => pageModes[page.session_page_num] === 'ai')
      .map((page) => page.session_page_num)
    extract(draftFiles, forceAiPages)
  }

  const clearPreview = () => {
    setDraftFiles([])
    setPreviewPages([])
    setPageModes({})
    setPreviewError(null)
    setPreviewLoading(false)
  }

  const isRunning = step === STEPS.UPLOADING || step === STEPS.RUNNING
  const isDone = step === STEPS.DONE
  const isError = step === STEPS.ERROR

  return (
    <div className="flex flex-col h-screen overflow-hidden" style={{ background: 'var(--bg-primary)' }}>
      <Header view={isDone ? view : 'extract'} onViewChange={isDone ? setView : undefined} />
      <BackendBanner status={backendStatus} />

      {isDone && view === 'compare' ? (
        <div className="flex-1 overflow-hidden">
          <CompareView invoices={invoices} onBack={() => setView('extract')} />
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto">
          <div className="max-w-6xl mx-auto px-6 py-8 flex flex-col gap-6">
            {step === STEPS.IDLE && previewPages.length === 0 && (
              <div className="animate-fade-in">
                <h1 className="font-display text-4xl leading-tight tracking-tight" style={{ color: 'var(--text-primary)' }}>
                  Invoice<br />
                  <span style={{ color: 'var(--tomato)' }}>Intelligence.</span>
                </h1>
                <p className="mt-2 text-sm max-w-sm" style={{ color: 'var(--text-muted)' }}>
                  Upload TK Fresh invoices or purchase receipts. Review every page, choose OCR or AI, then process.
                </p>
              </div>
            )}

            {step === STEPS.IDLE && previewPages.length === 0 && !previewLoading && (
              <DropZone onPreview={handlePreview} disabled={isRunning} />
            )}

            {step === STEPS.IDLE && previewLoading && (
              <ProgressPanel step={STEPS.RUNNING} progress={10} stepLabel="Analysing page quality…" error={null} />
            )}

            {previewError && step === STEPS.IDLE && (
              <div className="card p-4" style={{ borderColor: 'rgba(239,68,68,0.25)', background: 'rgba(239,68,68,0.06)' }}>
                <p className="text-sm" style={{ color: '#fca5a5' }}>{previewError}</p>
              </div>
            )}

            {step === STEPS.IDLE && previewPages.length > 0 && (
              <PagePreviewGallery
                pages={previewPages}
                files={draftFiles}
                pageModes={pageModes}
                onTogglePage={handleTogglePage}
                onProcess={handleProcess}
                onReset={clearPreview}
                loading={previewLoading}
              />
            )}

            {(isRunning || (isError && !isDone)) && (
              <ProgressPanel step={step} progress={progress} stepLabel={stepLabel} error={error} />
            )}

            {isError && (
              <button onClick={handleReset} className="btn-ghost self-start text-xs">
                Try Again
              </button>
            )}

            {isDone && (
              <>
                <DownloadBar jobId={jobId} invoices={invoices} onReset={handleReset} />
                <InvoiceSummaryTable
                  invoices={invoices}
                  onSelect={setSelectedInvoice}
                  selectedId={selectedInvoice}
                />
                {selectedInvoice !== null && (
                  <InvoiceDetail
                    invoice={invoices[selectedInvoice]}
                    onClose={() => setSelectedInvoice(null)}
                  />
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
