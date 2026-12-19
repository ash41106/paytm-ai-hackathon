import { useEffect, useState } from 'react'
import { TrendingUp } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { Ladder, MerchantId } from '../api/types'
import { Badge, Card } from './ui'

/** Credit Limit Ladder: current rung, the exact criteria for the next one with progress, and the freeze/downgrade rules. */
export default function LadderCard({ merchantId, tick }: { merchantId: MerchantId; tick: number }) {
  const [l, setL] = useState<Ladder | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    setL(null)
    api.ladder(merchantId).then((r) => { setL(r); setErr(null) }).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }, [merchantId, tick])
  if (err) return <Card title="Credit Limit Ladder" icon={<TrendingUp className="h-4 w-4 text-cyan" />}><div className="text-xs text-bad">{err}</div></Card>
  if (!l || !l.eligible) return null
  const tone = l.status === 'ACTIVE' ? 'ok' : l.status === 'PAUSED' ? 'warn' : 'bad'
  return (
    <Card title="Credit Limit Ladder" icon={<TrendingUp className="h-4 w-4 text-cyan" />} right={<Badge tone={tone}>{l.status}</Badge>}>
      <ol data-testid="ladder" className="flex gap-1">
        {l.rungs.map((r) => (
          <li key={r.rung} className={`flex-1 rounded-lg px-2 py-1.5 text-center text-[11px] ${r.rung === l.current?.rung ? 'bg-navy text-white' : r.rung < (l.current?.rung ?? 0) ? 'bg-emerald-100 text-emerald-800' : 'bg-canvas text-slate-600'}`}>
            <div className="font-semibold">{r.name}</div><div className="num">{inr(r.amount_inr)}</div>
          </li>
        ))}
      </ol>
      {l.headline && <div data-testid="ladder-headline" className="mt-2 text-sm font-semibold text-navy">{l.headline}</div>}
      {l.next && (
        <ul className="mt-2 space-y-1.5">
          {l.next.criteria.map((c) => (
            <li key={c.id} className="text-xs">
              <div className="flex justify-between"><span className={c.met ? 'text-ok' : 'text-slate-600'}>{c.met ? '✔' : '○'} {c.label}</span><span className="num text-slate-500">{c.current} / {c.target}</span></div>
              <div className="mt-0.5 h-1.5 rounded bg-canvas"><div className={`h-1.5 rounded ${c.met ? 'bg-ok' : 'bg-cyan'}`} style={{ width: `${c.progress_pct}%` }} /></div>
            </li>
          ))}
        </ul>
      )}
      {l.basis && <div className="mt-2 text-[11px] text-slate-600">Sales basis: min(90-day avg ₹{Math.round(l.basis.avg90_monthly_inr).toLocaleString('en-IN')}, 30-day run-rate ₹{Math.round(l.basis.runrate30_monthly_inr).toLocaleString('en-IN')}) per month. {l.basis.growth_note}</div>}
      {l.rules && <div className="mt-1 text-[11px] text-slate-500">Pause: {l.rules.pause} Downgrade: {l.rules.downgrade} Caps: {l.rules.caps}</div>}
      {l.signals && <div className="text-[11px] text-slate-400">Sales growth {l.signals.gmv_growth_pct}% · Soundbox active {l.signals.soundbox_active_last_30}/30 · repayments from the {l.signals.repayment_source}</div>}
    </Card>
  )
}
