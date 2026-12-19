import { useEffect, useRef, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { BadgeIndianRupee, Info, SlidersHorizontal } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { Economics, EconomicsInput } from '../api/types'
import { Badge, Card, ErrorBox, Kpi, Spinner } from './ui'

const DEFAULTS: EconomicsInput = {
  scenario: 'base', active_soundbox_merchants: 3_000_000, eligible_pct: 35, offer_conversion_pct: 12,
  avg_loan_ticket_inr: 62_500, tenure_days: 93, repeat_pct: 50, apr_pct: 23.31, lender_fee_pct: 2.21,
  fee_share_pct: 60, interest_share_pct: 8, collection_fee_pct: 0.5, bridge_share_pct: 10, dlg_pct: 3, lgd_pct: 65,
  pd_multiplier: 2.5, flex_loss_reduction_pct: 0, cost_to_serve_inr: 500, fraud_graph_prevention_pct: 85,
}
type K = Exclude<keyof EconomicsInput, 'scenario'>
const SLIDERS: { key: K; label: string; min: number; max: number; step: number; fmt: (v: number) => string; hyp?: boolean }[] = [
  { key: 'active_soundbox_merchants', label: 'Active Soundbox base', min: 1_000_000, max: 10_000_000, step: 250_000, fmt: (v) => `${(v / 1e6).toFixed(2)}M` },
  { key: 'eligible_pct', label: 'Eligible for credit (hypothesis)', min: 10, max: 70, step: 1, fmt: (v) => `${v}%`, hyp: true },
  { key: 'offer_conversion_pct', label: 'Offer conversion (hypothesis)', min: 2, max: 30, step: 0.5, fmt: (v) => `${v}%`, hyp: true },
  { key: 'avg_loan_ticket_inr', label: 'Avg ticket (demo book)', min: 10000, max: 300000, step: 2500, fmt: (v) => `₹${(v / 1000).toFixed(1)}K` },
  { key: 'tenure_days', label: 'Tenure (F3 expected days)', min: 14, max: 180, step: 1, fmt: (v) => `${v} d` },
  { key: 'repeat_pct', label: 'Repeat borrowing (hypothesis)', min: 0, max: 100, step: 5, fmt: (v) => `${v}%`, hyp: true },
  { key: 'apr_pct', label: 'Lender APR (priced lenders)', min: 10, max: 36, step: 0.25, fmt: (v) => `${v}%` },
  { key: 'lender_fee_pct', label: 'Lender processing fee', min: 0, max: 5, step: 0.05, fmt: (v) => `${v}%` },
  { key: 'fee_share_pct', label: 'Paytm share of fee', min: 0, max: 100, step: 5, fmt: (v) => `${v}%` },
  { key: 'interest_share_pct', label: 'Paytm share of interest', min: 0, max: 30, step: 1, fmt: (v) => `${v}%` },
  { key: 'collection_fee_pct', label: 'Collection fee (of collected)', min: 0, max: 2, step: 0.05, fmt: (v) => `${v}%` },
  { key: 'bridge_share_pct', label: 'Bridge share (₹0 fee)', min: 0, max: 50, step: 5, fmt: (v) => `${v}%` },
  { key: 'dlg_pct', label: 'DLG (RBI cap 5%)', min: 0, max: 5, step: 0.5, fmt: (v) => `${v}%` },
  { key: 'pd_multiplier', label: 'PD calibration × scorecard (×2.5 until live vintages)', min: 0.5, max: 6, step: 0.1, fmt: (v) => `×${v}` },
  { key: 'lgd_pct', label: 'LGD', min: 20, max: 100, step: 5, fmt: (v) => `${v}%` },
  { key: 'flex_loss_reduction_pct', label: 'Flex loss credit (bull only by default)', min: 0, max: 60, step: 5, fmt: (v) => `${v}%`, hyp: true },
  { key: 'cost_to_serve_inr', label: 'Cost to serve / loan', min: 100, max: 2000, step: 50, fmt: (v) => `₹${v}` },
]
const cr = (v: number) => `₹${v.toLocaleString('en-IN', { maximumFractionDigits: 2 })} Cr`

export default function PaytmProfitView() {
  const [input, setInput] = useState<EconomicsInput>(DEFAULTS)
  const [data, setData] = useState<Economics | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [src, setSrc] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    api.economicsDefaults().then((d) => {
      const { source, ...rest } = d
      setSrc(source)
      setInput((i) => ({ ...i, ...rest }))
    }).catch(() => undefined)
  }, [])
  useEffect(() => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      api.economics(input).then((r) => { setData(r); setErr(null) }).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
    }, 150)
    return () => window.clearTimeout(timer.current)
  }, [input])

  const pl = data?.per_loan
  const an = data?.annual
  return (
    <div className="space-y-5">
      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Paytm P&L · LSP and distributor</div>
        <h1 className="text-2xl font-bold text-navy">Unit economics: what Paytm earns per loan, after losses, DLG and cost to serve</h1>
        <div className="text-sm text-slate-500">Off balance sheet except the DLG of up to {input.dlg_pct}% of the book. {src && `Ticket, tenure, APR and fee: ${src}.`}</div>
      </div>
      {err && <ErrorBox error={err} />}
      <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
        <Card title="Levers" icon={<SlidersHorizontal className="h-4 w-4 text-cyan" />}
          right={<div className="flex gap-1">{(['bear', 'base', 'bull'] as const).map((s) => (
            <button key={s} data-testid={`scenario-${s}`} onClick={() => setInput({ ...input, scenario: s })}
              className={`rounded px-2 py-0.5 text-xs font-semibold ${input.scenario === s ? 'bg-navy text-white' : 'bg-canvas text-slate-600'}`}>{s}</button>))}</div>}>
          <div className="space-y-3">
            {SLIDERS.map((s) => (
              <label key={s.key} className="block">
                <div className="flex justify-between text-xs">
                  <span className={`font-medium ${s.hyp ? 'italic text-amber-700' : 'text-slate-600'}`}>{s.label}</span>
                  <span className="num font-bold text-navy">{s.fmt(input[s.key])}</span>
                </div>
                <input type="range" min={s.min} max={s.max} step={s.step} value={input[s.key]}
                  onChange={(e) => setInput({ ...input, [s.key]: Number(e.target.value) })}
                  className="mt-1 w-full cursor-pointer accent-[#00BAF2]" aria-label={s.label} />
              </label>
            ))}
            <div className="text-[11px] text-amber-700">Italic = hypothesis, to be validated on live cohorts.</div>
          </div>
        </Card>
        {!data ? <Spinner /> : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Kpi label={`Annual net (${input.scenario})`} value={cr(an!.net_cr)} sub={`${an!.loans.toLocaleString('en-IN')} loans · ${cr(an!.disbursed_cr)} disbursed`} tone={an!.net_cr > 0 ? 'ok' : 'warn'} />
              <Kpi label="Net per loan" value={inr(pl!.net_inr)} sub={`${pl!.net_margin_bps_of_ticket} bps of ticket`} tone={pl!.net_inr > 0 ? 'ok' : 'warn'} />
              <Kpi label="Credit cost" value={`${pl!.annual_credit_cost_pct}% / yr`} sub={`${pl!.expected_loss_rate_pct}% per ${pl!.tenure_days}-day loan · break-even ${data.break_even.loss_rate_pct ?? '∞'}%`} tone={data.break_even.headroom_x !== null && data.break_even.headroom_x < 1.5 ? 'warn' : 'ok'} />
              <Kpi label="DLG cash Paytm posts" value={cr(an!.dlg_deposit_cash_cr)} sub={`deposit · top-up ${cr(an!.dlg_topup_cash_cr)} / yr`} />
            </div>
            <Card title="Model (scorecard) vs CFO plan" icon={<Info className="h-4 w-4 text-cyan" />}>
              <table data-testid="views" className="w-full text-xs">
                <thead className="text-[11px] uppercase text-slate-500"><tr><th className="text-left">View</th><th>PD ×</th><th>Credit cost / yr</th><th>Net / loan</th><th>Annual net</th></tr></thead>
                <tbody>
                  {([['Model (scorecard PDs as trained)', data.views.model_scorecard], [`This view (${input.scenario})`, { annual_net_cr: an!.net_cr, net_per_loan_inr: an!.loans ? an!.net_cr * 1e7 / an!.loans : 0, annual_credit_cost_pct: pl!.annual_credit_cost_pct, pd_multiplier: pl!.pd_multiplier, loss_rate_pct: pl!.expected_loss_rate_pct }],
                    ['CFO plan (PD ×3, LGD 70%, no Flex credit)', data.views.cfo_plan]] as [string, Economics['views']['cfo_plan']][]).map(([k, v]) => (
                    <tr key={k} className="border-t border-slate-100 text-center">
                      <td className="py-1 text-left">{k}</td><td>×{v.pd_multiplier}</td><td>{v.annual_credit_cost_pct}%</td>
                      <td className={v.net_per_loan_inr < 0 ? 'text-bad' : ''}>{inr(v.net_per_loan_inr)}</td>
                      <td className={`font-semibold ${v.annual_net_cr < 0 ? 'text-bad' : 'text-navy'}`}>{cr(v.annual_net_cr)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="mt-2 text-xs text-slate-600">Break-even at PD ×{data.break_even_pd_multiplier ?? '—'}. Paytm bears {an!.paytm_share_of_losses_pct}% of pool losses (DLG cap {input.dlg_pct}% of the pool; lender bears {cr(an!.lender_bears_cr)}).</div>
              <div data-testid="levers" className="mt-1 text-xs text-slate-600">
                <b>Levers to profit under the CFO plan</b> (each alone, to break even): {data.levers_to_profit_cfo_plan.filter((l) => l.break_even_value !== null)
                  .map((l) => `${l.lever} ${l.current} → ${l.break_even_value}`).join(' · ')}. Scale lowers fixed scoring cost only; it does not fix per-loan economics.
              </div>
              <div className="mt-1 text-[11px] text-amber-700">{data.pd_calibration_note}</div>
            </Card>
            <Card title="Per-loan P&L (who pays what)" icon={<BadgeIndianRupee className="h-4 w-4 text-cyan" />}
              right={<Badge tone={pl!.within_apr_cap ? 'ok' : 'bad'}>borrower all-in APR {pl!.all_in_apr_pct}% {pl!.within_apr_cap ? '≤ 36%' : '> 36%'}</Badge>}>
              <table data-testid="per-loan" className="w-full text-sm">
                <tbody>
                  {([
                    ['Ticket / tenure', `${inr(pl!.ticket_inr)} · ${pl!.tenure_days} days`],
                    ['Borrower pays lender: interest + fee', `${inr(pl!.borrower_interest_inr, 2)} + ${inr(pl!.borrower_processing_fee_inr, 2)}`],
                    ['+ Paytm fee share (lender-paid)', inr(pl!.paytm_fee_share_inr, 2)],
                    ['+ Paytm interest share (lender-paid)', inr(pl!.paytm_interest_share_inr, 2)],
                    ['+ Collection fee', inr(pl!.paytm_collection_fee_inr, 2)],
                    ['− DLG payout (expected)', inr(pl!.dlg_payout_inr, 2)],
                    ['− Cost to serve', inr(pl!.cost_to_serve_inr, 2)],
                    ['− Scoring (allocated)', inr(pl!.scoring_allocated_inr, 2)],
                    ['(Bridge fee forgone, already excluded)', inr(pl!.bridge_fee_forgone_inr, 2)],
                    ['= Paytm net per loan', inr(pl!.net_inr, 2)],
                  ] as [string, string][]).map(([k, v]) => (
                    <tr key={k} className={`border-b border-slate-100 ${k.startsWith('=') ? 'font-bold text-navy' : ''}`}><td className="py-1">{k}</td><td className="num text-right">{v}</td></tr>
                  ))}
                </tbody>
              </table>
              <div className="mt-2 text-[11px] text-slate-600">{pl!.net_definition} {an!.dlg_cash_note}</div>
              <div className="mt-1 text-[11px] text-slate-500">Cost to serve: {Object.entries(pl!.cost_to_serve_breakdown).map(([k, v]) => `${k} ₹${v}`).join(' · ')}</div>
              <ul className="mt-2 list-disc pl-4 text-[11px] text-slate-500">{data.who_pays.map((w) => <li key={w}>{w}</li>)}</ul>
            </Card>
            <div className="grid gap-5 xl:grid-cols-2">
              <Card title="Scenarios (annual net)" icon={<Info className="h-4 w-4 text-cyan" />}>
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={(['bear', 'base', 'bull'] as const).map((s) => ({ name: s, value: data.scenarios[s].annual_net_cr }))}>
                    <CartesianGrid stroke="#EEF2F7" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 10 }} width={40} />
                    <Tooltip formatter={(v) => cr(Number(v))} />
                    <ReferenceLine y={0} stroke="#94A3B8" />
                    <Bar dataKey="value">{['bear', 'base', 'bull'].map((s) => <Cell key={s} fill={s === 'bear' ? '#F59E0B' : s === 'base' ? '#002970' : '#10B981'} />)}</Bar>
                  </BarChart>
                </ResponsiveContainer>
                <div className="text-[11px] text-slate-500">Bear: PD ×4, no Flex credit, conversion −30%, cost +30%, shares −20% (credit cost {data.scenarios.bear.annual_credit_cost_pct}%/yr). Base: PD ×2.5. Bull: PD ×1.5 with a 20% Flex credit, conversion +25%, cost −15%, shares +10%.</div>
              </Card>
              <Card title="Tornado: ±20% on each lever (Δ annual net)" icon={<Info className="h-4 w-4 text-cyan" />}>
                <div data-testid="tornado" className="space-y-1">
                  {data.tornado.slice(0, 10).map((t) => {
                    const max = Math.max(...data.tornado.map((x) => Math.max(Math.abs(x.low_cr), Math.abs(x.high_cr)))) || 1
                    return (
                      <div key={t.lever} className="grid grid-cols-[150px_1fr] items-center gap-2 text-[11px]">
                        <span className="truncate text-slate-600">{t.lever}</span>
                        <div className="relative h-3 rounded bg-canvas">
                          <div className="absolute left-1/2 top-0 h-3 w-px bg-slate-400" />
                          {[t.low_cr, t.high_cr].map((v, i) => (
                            <div key={i} className={`absolute top-0 h-3 ${v < 0 ? 'bg-amber-400' : 'bg-emerald-400'}`}
                              style={{ left: v < 0 ? `${50 - (Math.abs(v) / max) * 50}%` : '50%', width: `${(Math.abs(v) / max) * 50}%` }} />
                          ))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </Card>
            </div>
            <Card title="Losses (from the scorecard)" icon={<Info className="h-4 w-4 text-cyan" />}>
              <div className="text-xs text-slate-600">
                Band PD (annual, live scorecard): {Object.entries(data.losses.band_pd_annual_pct).map(([b, v]) => `${b} ${v}%`).join(' · ')} ×
                approved mix (hypothesis) {Object.entries(data.losses.band_mix).map(([b, v]) => `${b} ${(v * 100).toFixed(0)}%`).join(' · ')}
                {' '}→ {pl!.pd_annual_pct}% annual, {pl!.pd_per_loan_pct}% over the tenure × LGD {data.losses.lgd_pct}% × (1 − Flex {data.losses.flex_loss_reduction_pct}%) = <b>{pl!.expected_loss_rate_pct}%</b>.
              </div>
              <div className="mt-1 text-[11px] text-slate-500">{data.losses.flex_source}</div>
            </Card>
            <Card title={data.illustrative.label} icon={<Info className="h-4 w-4 text-warn" />}>
              <div data-testid="illustrative" className="text-xs text-slate-600">
                Partner fraud loss avoided (not Paytm revenue): {cr(data.illustrative.partner_fraud_loss_avoided_cr)} — {data.illustrative.fraud_assumption}. {data.illustrative.soundbox_retention_note}
              </div>
            </Card>
          </div>
        )}
      </div>
    </div>
  )
}
