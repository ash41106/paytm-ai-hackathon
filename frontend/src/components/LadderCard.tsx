import { useEffect, useState } from 'react'
import { TrendingUp } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { Ladder, MerchantId } from '../api/types'
import { Badge, Card } from './ui'

/** Credit Limit Ladder: current rung, the exact criteria for the next one with progress, and the freeze/downgrade rules. */
function WhatIf({ merchantId, base, score0 }: { merchantId: MerchantId; base: Ladder; score0: number }) {
  const [sales, setSales] = useState(Math.round((base.basis?.conservative_basis_inr ?? 100000) * 1.5 / 10000) * 10000)  // start at +50% sales to show unlocking
  const [score, setScore] = useState(score0)  // starts at the merchant's CURRENT score
  const [w, setW] = useState<(Ladder & { label: string }) | null>(null)
  useEffect(() => {
    const t = window.setTimeout(() => { api.ladderWhatIf(merchantId, sales, score).then(setW).catch(() => setW(null)) }, 200)
    return () => window.clearTimeout(t)
  }, [merchantId, sales, score])
  return (
    <div data-testid="ladder-what-if" className="mt-3 rounded-xl border border-dashed border-cyan/50 p-3">
      <div className="text-xs font-semibold text-cyan">What-if (illustrative: your actual limit and offers are unchanged)</div>
      <label className="mt-1 block text-[11px] text-slate-600">Monthly UPI sales ₹{sales.toLocaleString('en-IN')}
        <input type="range" min={20000} max={1000000} step={10000} value={sales} onChange={(e) => setSales(Number(e.target.value))}
          className="w-full accent-[#00BAF2]" aria-label="What-if monthly sales" /></label>
      <label className="block text-[11px] text-slate-600">PulseCredit score {score}
        <input type="range" min={600} max={850} step={5} value={score} onChange={(e) => setScore(Number(e.target.value))}
          className="w-full accent-[#00BAF2]" aria-label="What-if score" /></label>
      {w && (
        <div className="mt-1 flex gap-1 text-[11px]">
          {w.rungs.map((r) => (
            <div key={r.rung} className={`flex-1 rounded px-1.5 py-1 text-center ${r.uplift ? 'bg-emerald-50 text-emerald-800' : 'bg-canvas text-slate-500'}`}>
              <div className="font-semibold">{r.name}</div><div className="num">{inr(r.amount_inr)}</div>
              {r.band_floor && <div>score {r.band_floor}+</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function LadderCard({ merchantId, tick, score }: { merchantId: MerchantId; tick: number; score: number }) {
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
      <div className="text-[11px] text-slate-500">On-time streak: {l.on_time_streak_weeks ?? 0} week(s) (modelled collections)</div>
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
      {l.weeks && l.weeks.length > 0 && (
        <div className="mt-1 text-[11px] text-slate-500">On-time weeks (modelled collections, F3 ledger): {l.weeks.map((w) => `${w.on_time ? '✔' : '✖'} ${Math.round(w.progress_pct)}% of ₹${Math.round(w.due_inr)} due`).join(' · ')}</div>
      )}
      <WhatIf merchantId={merchantId} base={l} score0={score} />
      {l.signals && <div className="text-[11px] text-slate-400">Sales growth {l.signals.gmv_growth_pct}% · Soundbox active {l.signals.soundbox_active_last_30}/30 · repayments from the {l.signals.repayment_source}</div>}
    </Card>
  )
}
