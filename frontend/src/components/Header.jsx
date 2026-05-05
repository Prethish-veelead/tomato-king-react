import { Scan, Layers } from 'lucide-react'

export function Header({ view, onViewChange }) {
  const canCompare = typeof onViewChange === 'function'

  return (
    <header className="flex items-center justify-between px-8 py-4 border-b"
      style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-secondary)' }}>

      {/* Logo */}
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg flex items-center justify-center"
          style={{ background: 'var(--tomato)', boxShadow: '0 0 16px var(--tomato-glow)' }}>
          <Scan size={16} className="text-white" />
        </div>
        <div>
          <span className="font-display text-lg text-white leading-none tracking-tight">TomatoKing</span>
          <span className="block font-mono text-[10px] tracking-[0.15em] uppercase"
            style={{ color: 'var(--text-dim)' }}>Document Extractor</span>
        </div>
      </div>

      {/* View toggle */}
      <nav className="flex items-center gap-1 p-1 rounded-lg" style={{ background: 'var(--bg-card)', border: '1px solid var(--border-subtle)' }}>
        {[
          { id: 'extract',  label: 'Extract',   icon: Scan },
          { id: 'compare',  label: 'Compare',   icon: Layers },
        ].map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => onViewChange?.(id)}
            disabled={id === 'compare' && !canCompare}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all duration-150"
            style={{
              background: view === id ? 'var(--tomato)'   : 'transparent',
              color:      view === id ? 'white'            : (id === 'compare' && !canCompare ? 'var(--text-dim)' : 'var(--text-muted)'),
              opacity:    id === 'compare' && !canCompare ? 0.5 : 1,
              cursor:     id === 'compare' && !canCompare ? 'not-allowed' : 'pointer',
            }}
          >
            <Icon size={13} />
            {label}
          </button>
        ))}
      </nav>
    </header>
  )
}
