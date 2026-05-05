import { useCallback, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import { Upload, FileText, X, Zap } from 'lucide-react'
import clsx from 'clsx'

export function DropZone({ onPreview, disabled }) {
  const [files, setFiles] = useState([])

  const onDrop = useCallback((accepted) => {
    setFiles((prev) => {
      const names = new Set(prev.map((f) => f.name))
      return [...prev, ...accepted.filter((f) => !names.has(f.name))]
    })
  }, [])

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'application/pdf': ['.pdf'], 'image/*': ['.png', '.jpg', '.jpeg', '.tiff', '.bmp'] },
    disabled,
    multiple: true,
  })

  const removeFile = (name) => setFiles((f) => f.filter((x) => x.name !== name))

  const handleSubmit = () => {
    if (files.length === 0 || disabled) return
    onPreview(files)
  }

  const totalSize = files.reduce((acc, f) => acc + f.size, 0)
  const fmtSize = (n) => n > 1_000_000 ? `${(n / 1_000_000).toFixed(1)} MB` : `${(n / 1000).toFixed(0)} KB`

  return (
    <div className="flex flex-col gap-5 animate-slide-up">
      {/* Drop target */}
      <div
        {...getRootProps()}
        className={clsx(
          'relative rounded-2xl border-2 border-dashed transition-all duration-200 cursor-pointer overflow-hidden',
          'flex flex-col items-center justify-center gap-4 py-16 px-8',
          isDragActive
            ? 'border-tomato-500 bg-[rgba(232,64,64,0.06)]'
            : 'border-[rgba(255,255,255,0.12)] hover:border-[rgba(255,255,255,0.22)] bg-[var(--bg-card)]'
        )}
      >
        <input {...getInputProps()} />

        {/* Animated bg grid */}
        <div className="absolute inset-0 opacity-[0.03]"
          style={{ backgroundImage: 'linear-gradient(var(--text-primary) 1px, transparent 1px), linear-gradient(90deg, var(--text-primary) 1px, transparent 1px)', backgroundSize: '40px 40px' }} />

        <div className={clsx(
          'w-16 h-16 rounded-2xl flex items-center justify-center transition-all duration-200',
          isDragActive ? 'scale-110' : ''
        )}
          style={{ background: isDragActive ? 'var(--tomato)' : 'var(--bg-hover)', boxShadow: isDragActive ? '0 0 32px var(--tomato-glow)' : 'none' }}>
          <Upload size={28} className={isDragActive ? 'text-white' : ''} style={{ color: isDragActive ? 'white' : 'var(--text-muted)' }} />
        </div>

        <div className="text-center relative z-10">
          <p className="font-medium text-base" style={{ color: 'var(--text-primary)' }}>
            {isDragActive ? 'Drop to extract' : 'Drop PDFs or images here'}
          </p>
          <p className="text-sm mt-1" style={{ color: 'var(--text-muted)' }}>
            or <span style={{ color: 'var(--tomato)' }}>browse files</span> · PDF, PNG, JPG, TIFF supported
          </p>
        </div>
      </div>

      {/* File list */}
      {files.length > 0 && (
        <div className="card divide-y" style={{ divideColor: 'var(--border-subtle)' }}>
          {files.map((f) => (
            <div key={f.name} className="flex items-center gap-3 px-4 py-3">
              <FileText size={15} style={{ color: 'var(--tomato)', flexShrink: 0 }} />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium truncate" style={{ color: 'var(--text-primary)' }}>{f.name}</p>
                <p className="text-xs" style={{ color: 'var(--text-dim)' }}>{fmtSize(f.size)}</p>
              </div>
              <button onClick={() => removeFile(f.name)} className="p-1 rounded transition-colors hover:bg-[var(--bg-hover)]"
                style={{ color: 'var(--text-dim)' }}>
                <X size={13} />
              </button>
            </div>
          ))}

          {files.length > 1 && (
            <div className="px-4 py-2.5 flex items-center justify-between">
              <span className="text-xs font-mono" style={{ color: 'var(--text-dim)' }}>
                {files.length} files · {fmtSize(totalSize)}
              </span>
              <button onClick={() => setFiles([])} className="text-xs" style={{ color: 'var(--text-dim)' }}>
                Clear all
              </button>
            </div>
          )}
        </div>
      )}

      {/* Action */}
      <div className="flex items-center gap-3">
        <button
          className="btn-primary flex-1 justify-center"
          onClick={handleSubmit}
          disabled={files.length === 0 || disabled}
        >
          <Zap size={15} />
          Review {files.length > 0 ? `${files.length} file${files.length > 1 ? 's' : ''}` : 'Documents'}
        </button>
      </div>
    </div>
  )
}
