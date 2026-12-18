import type { ReactNode } from 'react'
import { AlertTriangle, Loader2 } from 'lucide-react'

export function Card({ title, icon, right, children, className = '' }: {
  title?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || right) && (
        <header className="mb-4 flex items-start justify-between gap-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-navy">
            {icon}
            {title}
          </h3>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Kpi({ label, value, sub, tone = 'navy' }: {
  label: string; value: ReactNode; sub?: ReactNode; tone?: 'navy' | 'ok' | 'warn' | 'bad' | 'cyan'
}) {
  const color = { navy: 'text-navy', ok: 'text-ok', warn: 'text-warn', bad: 'text-bad', cyan: 'text-cyan' }[tone]
  return (
    <div className="card px-4 py-3.5">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`num mt-1 text-2xl font-bold ${color}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
    </div>
  )
}

export function Spinner({ label = 'Computing on the PulseCredit engine…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
      <Loader2 className="h-5 w-5 animate-spin text-cyan" /> {label}
    </div>
  )
}

export function ErrorBox({ error, action }: { error: string; action?: ReactNode }) {
  return (
    <div className="card flex items-start gap-3 border-bad/30 bg-red-50/60 p-5 text-sm text-red-800">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-bad" />
      <div className="flex-1">
        <div className="font-semibold">Request blocked</div>
        <div className="mt-0.5">{error}</div>
        {action && <div className="mt-3">{action}</div>}
      </div>
    </div>
  )
}

/** 300–900 semicircle gauge. */
export function ScoreGauge({ score, size = 180 }: { score: number; size?: number }) {
  const t = Math.min(1, Math.max(0, (score - 300) / 600))
  const r = 70
  const cx = 90
  const cy = 86
  const arc = (from: number, to: number) => {
    const a0 = Math.PI * (1 - from)
    const a1 = Math.PI * (1 - to)
    const x0 = cx + r * Math.cos(a0), y0 = cy - r * Math.sin(a0)
    const x1 = cx + r * Math.cos(a1), y1 = cy - r * Math.sin(a1)
    return `M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`
  }
  const color = score >= 700 ? '#10B981' : score >= 600 ? '#F59E0B' : '#EF4444'
  const band = score >= 750 ? 'Excellent' : score >= 700 ? 'Good' : score >= 600 ? 'Fair' : 'High Risk'
  return (
    <svg viewBox="0 0 180 104" width={size} height={size * 0.58} role="img" aria-label={`PulseCredit score ${score}`}>
      <path d={arc(0, 1)} stroke="#E2E8F0" strokeWidth="14" fill="none" strokeLinecap="round" />
      <path d={arc(0, Math.max(0.001, t))} stroke={color} strokeWidth="14" fill="none" strokeLinecap="round" />
      <text x={cx} y={cy - 12} textAnchor="middle" className="num" fontSize="30" fontWeight="800" fill="#002970">{score}</text>
      <text x={cx} y={cy + 6} textAnchor="middle" fontSize="11" fontWeight="600" fill={color}>{band}</text>
      <text x={cx - r} y={cy + 16} textAnchor="middle" fontSize="9" fill="#94A3B8">300</text>
      <text x={cx + r} y={cy + 16} textAnchor="middle" fontSize="9" fill="#94A3B8">900</text>
    </svg>
  )
}

export function Badge({ tone, children }: { tone: 'ok' | 'warn' | 'bad' | 'cyan' | 'slate'; children: ReactNode }) {
  const cls = {
    ok: 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200',
    warn: 'bg-amber-50 text-amber-700 ring-1 ring-amber-200',
    bad: 'bg-red-50 text-red-700 ring-1 ring-red-200',
    cyan: 'bg-sky-50 text-sky-700 ring-1 ring-sky-200',
    slate: 'bg-slate-100 text-slate-600 ring-1 ring-slate-200',
  }[tone]
  return <span className={`chip ${cls}`}>{children}</span>
}
