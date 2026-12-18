import { useEffect, useRef, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { BadgeIndianRupee, Info, SlidersHorizontal } from 'lucide-react'
import { api } from '../api/client'
import type { Economics, EconomicsInput } from '../api/types'
import { Card, Spinner } from './ui'

const DEFAULTS: EconomicsInput = {
  active_soundbox_merchants: 3_000_000,
  eligible_pct: 35,
  offer_conversion_pct: 12,
  avg_loan_ticket_inr: 75000,
  flex_edi_npa_reduction_bps: 180,
  fraud_graph_prevention_pct: 85,
}

const SLIDERS: { key: keyof EconomicsInput; label: string; min: number; max: number; step: number; fmt: (v: number) => string }[] = [
  { key: 'active_soundbox_merchants', label: 'Active Soundbox base', min: 1_000_000, max: 10_000_000, step: 250_000, fmt: (v) => `${(v / 1e6).toFixed(2)}M` },
  { key: 'eligible_pct', label: 'Eligible for credit', min: 10, max: 70, step: 1, fmt: (v) => `${v}%` },
  { key: 'offer_conversion_pct', label: 'Offer conversion', min: 2, max: 30, step: 0.5, fmt: (v) => `${v}%` },
  { key: 'avg_loan_ticket_inr', label: 'Avg loan ticket', min: 15000, max: 300000, step: 5000, fmt: (v) => `₹${(v / 1000).toFixed(0)}K` },
  { key: 'flex_edi_npa_reduction_bps', label: 'Flex-EDI NPA reduction', min: 0, max: 400, step: 10, fmt: (v) => `${v} bps` },
  { key: 'fraud_graph_prevention_pct', label: 'Fraud-graph catch rate', min: 0, max: 100, step: 1, fmt: (v) => `${v}%` },
]

const cr = (v: number) => `₹${v.toLocaleString('en-IN', { maximumFractionDigits: 1 })} Cr`

export default function PaytmProfitView() {
  const [input, setInput] = useState<EconomicsInput>(DEFAULTS)
  const [data, setData] = useState<Economics | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { api.economics(input).then(setData).catch(() => undefined) }, 150)
    return () => window.clearTimeout(timer.current)
  }, [input])

  const k = data?.kpis

  return (
    <div className="space-y-5">
      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Paytm direct P&L · LSP model</div>
        <h1 className="text-2xl font-bold text-navy">How PulseCredit makes money for Paytm, with zero balance-sheet risk</h1>
      </div>

      <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
        <Card title="Business levers" icon={<SlidersHorizontal className="h-4 w-4 text-cyan" />}>
          <div className="space-y-4">
            {SLIDERS.map((s) => (
              <label key={s.key} className="block">
                <div className="flex justify-between text-xs">
                  <span className="font-medium text-slate-600">{s.label}</span>
                  <span className="num font-bold text-navy">{s.fmt(input[s.key])}</span>
                </div>
                <input type="range" min={s.min} max={s.max} step={s.step} value={input[s.key]}
                  onChange={(e) => setInput({ ...input, [s.key]: Number(e.target.value) })}
                  className="mt-1 w-full cursor-pointer accent-[#00BAF2]" />
              </label>
            ))}
            <button onClick={() => setInput(DEFAULTS)} className="text-xs font-semibold text-cyan hover:underline">Reset to base case</button>
          </div>
        </Card>

        {!k || !data ? <Spinner /> : (
          <div className="space-y-5">
            <div className="card relative overflow-hidden bg-gradient-to-r from-navy to-[#0b4bb3] p-6 text-white">
              <div className="flex items-center gap-2 text-sm text-cyan"><BadgeIndianRupee className="h-5 w-5" /> Annualised Paytm net revenue</div>
              <div className="num mt-1 text-5xl font-extrabold">{cr(k.annual_net_revenue_cr)}</div>
              <div className="mt-2 text-sm text-white/75">
                {k.borrowers.toLocaleString('en-IN')} borrowers · {cr(k.disbursed_cr)} disbursed by NBFC partners · CAC <b className="text-emerald-300">₹{k.cac_inr}</b> · ₹{k.revenue_per_borrower_inr.toLocaleString('en-IN')} per borrower
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
              <Big label="Origination fee (2.0%)" value={cr(k.origination_fee_cr)} sub="Upfront LSP sourcing fee" />
              <Big label="Servicing trail (0.75%)" value={cr(k.servicing_fee_cr)} sub="Soundbox settlement waterfall" />
              <Big label="Fraud loss prevented" value={cr(k.fraud_loss_prevented_cr)} sub={`+ ${cr(k.npa_loss_prevented_cr)} NPA avoided`} tone="ok" />
              <Big label="Retention LTV uplift" value={cr(k.retention_ltv_uplift_cr)} sub="Borrowers stay 2.4× longer · ₹125/mo" tone="ok" />
            </div>

            <div className="grid gap-5 xl:grid-cols-2">
              <Card title="Traditional fixed-EDI lending vs PulseCredit AI">
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={data.comparison} margin={{ left: 0, right: 8 }}>
                    <CartesianGrid stroke="#EEF2F7" vertical={false} />
                    <XAxis dataKey="metric" tick={{ fontSize: 11 }} interval={0} />
                    <YAxis tick={{ fontSize: 11 }} width={40} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="traditional" name="Traditional fixed-EDI" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="pulsecredit" name="PulseCredit AI" fill="#00BAF2" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </Card>
              <Card title="Annual revenue build-up (₹ Cr)">
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={data.waterfall} layout="vertical" margin={{ left: 10, right: 30 }}>
                    <CartesianGrid stroke="#EEF2F7" horizontal={false} />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(v) => cr(Number(v))} />
                    <Bar dataKey="value" radius={[3, 3, 3, 3]} label={{ position: 'right', fontSize: 11, formatter: (v: unknown) => Number(v).toFixed(1) }}>
                      {data.waterfall.map((w) => <Cell key={w.name} fill={w.value >= 0 ? '#002970' : '#EF4444'} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </Card>
            </div>

            <div className="card flex gap-3 p-4 text-xs text-slate-600">
              <Info className="h-4 w-4 shrink-0 text-cyan" />
              <div>
                <b>Assumptions (from /api/economics/simulate):</b>{' '}
                {Object.entries(data.assumptions).map(([key, v]) => `${key.replaceAll('_', ' ')}: ${v}`).join(' · ')}.
                Partner value (NPA + fraud avoided) of {cr(k.partner_value_cr)} gives Paytm leverage to negotiate higher take-rates; only 10% of it ({cr(k.take_rate_upside_cr)}) is counted in revenue.
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function Big({ label, value, sub, tone = 'navy' }: { label: string; value: string; sub: string; tone?: 'navy' | 'ok' }) {
  return (
    <div className="card p-4">
      <div className="text-[11px] font-semibold uppercase text-slate-500">{label}</div>
      <div className={`num mt-1 text-2xl font-extrabold ${tone === 'ok' ? 'text-ok' : 'text-navy'}`}>{value}</div>
      <div className="text-[11px] text-slate-400">{sub}</div>
    </div>
  )
}
