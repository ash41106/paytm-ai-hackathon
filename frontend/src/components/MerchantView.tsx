import { useEffect, useRef, useState } from 'react'
import {
  BadgeCheck, Ban, Building2, CalendarClock, Gauge, Lightbulb, Repeat, Sparkles, TrendingDown, Wallet,
} from 'lucide-react'
import { api, ApiError, inr, inrShort, pct } from '../api/client'
import type { Analysis, FlexSim, LenderId, MerchantId, Offer } from '../api/types'
import { Badge, Card, Kpi, ScoreGauge } from './ui'
import KfsModal from './KfsModal'
import { CostCompare, MaxTenureWarning, TrustCharter } from './FlexParts'

export default function MerchantView({ analysis, merchantId, onAccepted }: {
  analysis: Analysis; merchantId: MerchantId; onAccepted: () => void
}) {
  const a = analysis
  const f = a.features
  const rejected = a.decision !== 'AUTO_APPROVED' && a.decision !== 'APPROVED_FLEX_EDI'
  const fraudReject = a.decision === 'REJECTED_FRAUD'
  const [flexPct, setFlexPct] = useState(a.flex_edi.inputs.flex_pct)
  const [sim, setSim] = useState<FlexSim>(a.flex_edi)
  const [kfsLender, setKfsLender] = useState<LenderId | null>(null)
  const [offerAmount, setOfferAmount] = useState<number | undefined>(undefined)
  const eligibleOffers = a.offers.filter((o) => o.eligible)
  const [lenderId, setLenderId] = useState<LenderId | null>(a.priced_lender_id)
  const lender = eligibleOffers.find((o) => o.lender_id === lenderId) ?? eligibleOffers[0]
  const maxPct = lender?.max_flex_pct ?? 15
  const [simErr, setSimErr] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const seq = useRef(0)

  useEffect(() => { setSim(a.flex_edi); setFlexPct(a.flex_edi.inputs.flex_pct); setSimErr(null); setLenderId(a.priced_lender_id) }, [a])

  const resim = (v: number, o = lender) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      const id = ++seq.current
      api.flexSim(merchantId, v, o?.principal, o?.apr_pct)
        .then((r) => { if (id === seq.current) { setSim(r); setSimErr(null) } })
        .catch((e) => { if (id === seq.current) setSimErr(e instanceof ApiError ? e.message : String(e)) })
    }, 180)
  }
  const onSlide = (v: number) => { setFlexPct(v); resim(v) }
  const pickLender = (id: LenderId) => {
    const o = eligibleOffers.find((x) => x.lender_id === id)
    if (!o) return
    setLenderId(id)
    const v = Math.min(flexPct, o.max_flex_pct ?? 15)
    setFlexPct(v)
    resim(v, o)
  }
  const vs = sim.vs_fixed
  const pricedLender = lender && lender.apr_pct === sim.inputs.apr_pct ? lender.lender_name : undefined

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Merchant App · Paytm for Business</div>
          <h1 className="text-2xl font-bold text-navy">Namaste, {a.merchant.name.split(' ')[0]} 👋</h1>
          <div className="text-sm text-slate-500">{a.merchant.business} · {a.merchant.city} · Soundbox {a.merchant.soundbox_id}</div>
        </div>
        <div className="text-right text-xs text-slate-400">
          Decision {a.decision_id} · computed in {a.latency_ms} ms
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Kpi label="90-Day UPI GMV" value={inrShort(f.gmv_90d)} sub={`${f.txn_count_90d.toLocaleString('en-IN')} Soundbox txns`} />
        <Kpi label="Monthly GMV" value={inrShort(f.monthly_gmv)} sub={`Avg ticket ${inr(f.avg_ticket_size)}`} />
        <Kpi label="Sales from Repeat Customers" value={pct(f.repeat_sales_share)}
          sub={`${pct(f.repeat_customer_share)} of ${f.unique_payers} payers came back`}
          tone={f.repeat_sales_share > 0.5 ? 'ok' : 'warn'} />
        <Kpi label="Active Days" value={`${f.active_days}/90`} sub={`Volatility index ${f.cashflow_volatility_index.toFixed(2)}`}
          tone={f.cashflow_volatility_index > 0.6 ? 'warn' : 'ok'} />
        <div className="card flex flex-col items-center justify-center px-2 py-2">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">PulseCredit Score</div>
          <ScoreGauge score={a.scorecard.score} size={170} />
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <div className="space-y-5 lg:col-span-3">
          {rejected ? <RejectionCard a={a} /> : <ApprovalCard a={a} sim={sim} lender={lender} />}

          {!rejected && (
            <Card title="Flex-EDI: pay as you earn" icon={<Gauge className="h-4 w-4 text-cyan" />}
              right={<Badge tone="cyan">Live from /api/flex-edi/simulate</Badge>}>
              <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-500">Priced with lender:</span>
                {eligibleOffers.map((o) => (
                  <button key={o.lender_id} data-testid={`pick-${o.lender_id}`} onClick={() => pickLender(o.lender_id)}
                    className={`rounded-full px-2.5 py-1 font-semibold ${o.lender_id === lender?.lender_id ? 'bg-navy text-white' : 'bg-canvas text-slate-600'}`}>
                    {o.lender_name.split(' ')[0]} · {o.apr_pct}% · all-in {o.all_in_apr_pct}%
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-4">
                <span className="text-xs text-slate-500">5%</span>
                <input type="range" min={5} max={maxPct} step={0.5} value={flexPct}
                  onChange={(e) => onSlide(Number(e.target.value))}
                  className="h-2 flex-1 cursor-pointer accent-[#00BAF2]" aria-label="Flex-EDI revenue share percent" />
                <span className="text-xs text-slate-500" title="Highest % that keeps the all-in APR within 36% with this lender">{maxPct}%{maxPct < 15 ? ' (APR cap)' : ''}</span>
                <span className="num w-16 rounded-lg bg-navy px-2 py-1 text-center text-sm font-bold text-white">{flexPct}%</span>
              </div>
              {simErr && (
                <div role="alert" className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">
                  Could not update the simulation ({simErr}). Figures below are for {sim.inputs.flex_pct}%.
                </div>
              )}
              <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
                <Mini label="Avg daily deduction" value={inr(sim.avg_flex_deduction, 2)}
                  hint={`vs Fixed EDI ${inr(sim.fixed_edi, 2)} · cap ₹${sim.inputs.cap} · carry trigger ₹${sim.inputs.floor}`} good={vs.flex_avg_le_edi} />
                <Mini label="Expected tenure" value={sim.hits_max_tenure ? `${sim.tenure.max_days}+${sim.max_tenure.conversion_days} days` : `${sim.tenure.expected_days} days`}
                  hint={`max ${sim.tenure.max_days} · interest ${inr(sim.tenure.expected_interest_inr, 2)}`} warn={sim.hits_max_tenure} />
                <Mini label="Bounces (last 30d)" value={`${sim.summary.flex_bounces} vs ${sim.summary.fixed_bounces}`} hint="Flex vs Fixed EDI" good={sim.summary.flex_bounces < sim.summary.fixed_bounces} />
                <Mini label="Carried forward (30d)" value={inr(sim.summary.flex_carried_forward_inr, 2)}
                  hint={`${sim.summary.flex_subfloor_days} slow day(s) · penalty ₹0`} />
              </div>
              <MaxTenureWarning m={sim.max_tenure} />
              <div data-testid="vs-fixed" className={`mt-3 rounded-lg px-3 py-2 text-xs ${vs.flex_avg_le_edi ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'}`}>
                {vs.text}
              </div>
              <CostCompare c={sim.cost_comparison} />
              <p className="mt-3 text-xs text-slate-500">
                {sim.tenure.note} Recommended for you: {sim.default_flex_pct}% (the largest share that keeps your average
                daily deduction at or below the fixed EDI). Priced on {inr(sim.inputs.principal)} at {sim.inputs.apr_pct}% p.a.{pricedLender ? ` (${pricedLender})` : ' (underwriting rate)'};
                each lender's exact figures are in its KFS.
              </p>
              <div className="mt-4 border-t border-slate-100 pt-3">
                <TrustCharter items={sim.trust_charter} />
              </div>
            </Card>
          )}

          <Card title="Neutral multi-lender comparison" icon={<Building2 className="h-4 w-4 text-cyan" />}
            right={<span className="text-[11px] text-slate-400">RBI DLD 2025 · sorted by all-in APR · badges computed · no paid ranking</span>}>
            <div className="grid gap-3 md:grid-cols-3">
              {a.active_sanction ? (
                <div data-testid="active-loan" className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900 md:col-span-3">
                  <div className="font-semibold">Active loan · {a.active_sanction.sanction_id} with {a.active_sanction.lender_name}</div>
                  <div className="mt-1">KFS {a.active_sanction.kfs_id} · cooling-off until the end of {a.active_sanction.cooling_off_ends} · first deduction {a.active_sanction.first_deduction_on}</div>
                  <div className="mt-1 text-xs">New offers are hidden while this loan is active (one active sanction per merchant).</div>
                </div>
              ) : a.offers.map((o) => <OfferCard key={o.lender_id} o={o} onView={() => { pickLender(o.lender_id); setOfferAmount(undefined); setKfsLender(o.lender_id) }} />)}
            </div>
          </Card>
        </div>

        <div className="space-y-5 lg:col-span-2">
          {a.proactive_offer.show_offer && a.proactive_offer.offer && lender && (
            <div data-testid="proactive-offer" className="card border-warn/40 bg-amber-50/70 p-4">
              <div className="flex items-start gap-3">
                <TrendingDown className="mt-0.5 h-5 w-5 text-warn" />
                <div>
                  <div className="text-sm font-semibold text-amber-900">Cash-flow heads-up</div>
                  <div className="text-sm text-amber-800">{a.forecast.message}</div>
                  <div className="mt-2 text-sm font-semibold text-navy">{a.proactive_offer.offer.headline}</div>
                  <div className="mt-0.5 text-[11px] text-slate-500">{a.proactive_offer.offer.product} · {lender.lender_name}</div>
                  <button onClick={() => { setOfferAmount(a.proactive_offer.offer!.amount_inr); setKfsLender(lender.lender_id) }}
                    className="mt-2 rounded-lg bg-navy px-3 py-1.5 text-xs font-semibold text-white">
                    View KFS for {inr(a.proactive_offer.offer.amount_inr)}
                  </button>
                  {a.proactive_offer.delivery && (
                    <div className="mt-2 text-[11px] text-slate-500">
                      Nudge: {a.proactive_offer.delivery.channels.join(' + ') || 'muted (frequency cap)'} on {a.proactive_offer.delivery.send_on} at {a.proactive_offer.delivery.send_time_ist} IST
                      · quiet hours {a.proactive_offer.delivery.quiet_hours_ist} · {a.proactive_offer.delivery.frequency_cap}
                      {a.proactive_offer.delivery.soundbox_voice_hi && <div className="mt-0.5 italic">Soundbox: “{a.proactive_offer.delivery.soundbox_voice_hi}”</div>}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          <Card title={fraudReject ? 'Path to a fresh review' : rejected ? 'Path to eligibility' : 'Unlock a higher limit'} icon={<Lightbulb className="h-4 w-4 text-warn" />}>
            {a.counterfactuals.length === 0 && (
              <div className="text-sm text-slate-500">
                {rejected ? (a.rejection?.appeal ?? 'We re-check your Soundbox cash flow every day.') : 'No single step would raise your score or limit meaningfully right now.'}
              </div>
            )}
            {a.counterfactuals.some((c) => c.multi_step) && (
              <div className="mb-2 text-xs font-medium text-amber-700">Several steps are needed together to reach the {600} cut-off.</div>
            )}
            <ol className="space-y-3">
              {a.counterfactuals.map((c, i) => (
                <li key={c.feature} className="flex gap-3">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-navy text-xs font-bold text-white">{i + 1}</span>
                  <div className="text-sm">
                    <div className="text-slate-700">{c.action}</div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <Badge tone="cyan">+{c.score_delta} pts → {c.new_score}</Badge>
                      <Badge tone="slate">{c.horizon_days} days</Badge>
                      {c.limit_delta_inr > 0 && <Badge tone="ok">+{inr(c.limit_delta_inr)} limit</Badge>}
                      {c.apr_delta_pct < 0 && <Badge tone="ok">{c.apr_delta_pct.toFixed(1)}% APR</Badge>}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          </Card>

          <Card title="Why this score" icon={<Sparkles className="h-4 w-4 text-cyan" />}
            right={<span className="text-[11px] text-slate-400">Base {a.scorecard.base_score}</span>}>
            <ul className="space-y-1.5 text-sm">
              {a.scorecard.merchant_reason_codes.map((r) => (
                <li key={r.feature} className="flex justify-between gap-3">
                  <span className={r.value === null ? 'italic text-slate-400' : 'text-slate-600'}>{r.label}</span>
                  <span className={`num font-semibold ${r.points >= 0 ? 'text-ok' : 'text-bad'}`}>{r.points > 0 ? '+' : ''}{r.points}</span>
                </li>
              ))}
              <li className="flex justify-between gap-3 border-t border-slate-200 pt-1.5 font-semibold text-navy">
                <span>Base {a.scorecard.base_score} + factors = score</span>
                <span className="num">{a.scorecard.score}</span>
              </li>
            </ul>
          </Card>
        </div>
      </div>

      {kfsLender && (
        <KfsModal merchantId={merchantId} lenderId={kfsLender} amount={offerAmount}
          flexPct={offerAmount ? null : Math.min(flexPct, eligibleOffers.find((o) => o.lender_id === kfsLender)?.max_flex_pct ?? 15)}
          onClose={() => setKfsLender(null)} onAccepted={onAccepted} />
      )}
    </div>
  )
}

function Mini({ label, value, hint, good, warn }: { label: string; value: string; hint?: string; good?: boolean; warn?: boolean }) {
  return (
    <div className="rounded-xl bg-canvas px-3 py-2.5">
      <div className="text-[11px] font-medium uppercase text-slate-500">{label}</div>
      <div className={`num text-lg font-bold ${warn ? 'text-warn' : good ? 'text-ok' : 'text-navy'}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-400">{hint}</div>}
    </div>
  )
}

function ApprovalCard({ a, sim, lender }: { a: Analysis; sim: FlexSim; lender?: Offer }) {
  const seasonal = a.decision === 'APPROVED_FLEX_EDI'
  const eligible = a.offers.filter((o) => o.eligible)
  const maxLimit = eligible.length ? Math.max(...eligible.map((o) => o.principal)) : a.approved_limit
  return (
    <div className="card relative overflow-hidden bg-gradient-to-br from-navy to-[#0b4bb3] p-6 text-white">
      <div className="absolute -right-10 -top-10 h-40 w-40 rounded-full bg-cyan/20 blur-2xl" />
      <div className="flex items-center gap-2 text-sm font-semibold text-cyan">
        <BadgeCheck className="h-5 w-5" /> {seasonal ? 'Approved with Dynamic Flex-EDI' : 'Pre-approved · 1-tap disbursal'}
      </div>
      <div className="num mt-2 text-4xl font-extrabold">{inr(a.approved_limit)}</div>
      <div className="mt-1 text-sm text-white/75">
        Working capital{lender ? ` · ${lender.lender_name}: ${sim.inputs.apr_pct}% p.a., all-in ${lender.all_in_apr_pct}% at the default share · ${sim.tenure.expected_days}-day expected tenure at ${sim.inputs.flex_pct}%` : ''} · no collateral · no paperwork
        {maxLimit > a.approved_limit && <> · up to {inr(maxLimit)} with a seasonal-friendly lender</>}
      </div>
      <div className="mt-4 flex flex-wrap gap-2 text-xs">
        <span className="chip bg-white/10 text-white"><Wallet className="h-3.5 w-3.5" /> Flex-EDI avg {inr(sim.avg_flex_deduction)}/day (fixed EDI {inr(sim.fixed_edi)})</span>
        <span className="chip bg-white/10 text-white"><Repeat className="h-3.5 w-3.5" /> Auto-deducted from Soundbox settlement</span>
        <span className="chip bg-white/10 text-white"><CalendarClock className="h-3.5 w-3.5" /> 3-day free cooling-off</span>
      </div>
      {seasonal && (
        <div className="mt-4 rounded-xl bg-white/10 p-3 text-sm">
          A fixed EDI would bounce <b className="text-amber-300">{sim.summary.fixed_bounces}×</b> in the last 30 days of your off-season sales.
          With Flex-EDI that drops to <b className="text-emerald-300">{sim.summary.flex_bounces}</b>.
        </div>
      )}
    </div>
  )
}

function RejectionCard({ a }: { a: Analysis }) {
  const r = a.rejection
  if (a.decision === 'PENDING_REVIEW') {
    return (
      <div data-testid="pending-review" className="card border-warn/40 bg-amber-50/60 p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-amber-800"><CalendarClock className="h-5 w-5" /> Under review: decision within 2 working days</div>
        <p className="mt-2 text-sm text-slate-700">{r?.summary}</p>
        {r && r.evidence.length > 0 && (
          <ul className="mt-3 space-y-1.5">
            {r.evidence.map((e) => <li key={e} className="flex gap-2 text-sm text-slate-600"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warn" />{e}</li>)}
          </ul>
        )}
        <div className="mt-3 text-xs text-slate-600">{r?.appeal}</div>
        <div className="mt-1 text-xs text-slate-500">Questions or a complaint: Paytm Lending GRO · lending.gro@paytm.example · 0120-4456456 (simulated). Unresolved in 30 days: RBI Integrated Ombudsman (cms.rbi.org.in).</div>
      </div>
    )
  }
  return (
    <div className="card border-bad/40 p-6">
      <div className="flex items-center gap-2 text-sm font-semibold text-bad"><Ban className="h-5 w-5" /> {r?.title ?? 'Not eligible right now'}</div>
      <p className="mt-2 text-sm text-slate-700">{r?.summary ?? 'No credit line is available right now.'}</p>
      {r && (
        <ul className="mt-3 space-y-1.5">
          {r.evidence.map((e) => (
            <li key={e} className="flex gap-2 text-sm text-slate-600"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-bad" />{e}</li>
          ))}
        </ul>
      )}
      {a.decision === 'REJECTED_FRAUD' && (
        <div className="mt-4 grid grid-cols-3 gap-3">
          <Mini label="Fraud score" value={`${a.fraud.circular_fraud_score}/100`} />
          <Mini label="Reciprocity" value={pct(a.fraud.reciprocity_ratio)} />
          <Mini label="Closed loops" value={String(a.fraud.cycle_count)} />
        </div>
      )}
    </div>
  )
}

function OfferCard({ o, onView }: { o: Offer; onView: () => void }) {
  return (
    <div className={`flex flex-col rounded-xl border p-4 ${o.eligible ? 'border-slate-200 bg-white' : 'border-dashed border-slate-200 bg-slate-50 opacity-75'}`}>
      <div className="text-sm font-bold text-navy">{o.lender_name}</div>
      <div className="mt-0.5 flex flex-wrap gap-1">{o.badges.map((b) => <Badge key={b} tone="cyan">{b}</Badge>)}</div>
      {o.eligible ? (
        <>
          <div className="num mt-3 text-2xl font-extrabold text-navy">{inr(o.principal)}</div>
          <dl className="mt-2 space-y-1 text-xs text-slate-600">
            <Row k="Interest rate (nominal)" v={`${o.apr_pct}% p.a.`} />
            <Row k="All-in APR (incl. fee)" v={`${o.all_in_apr_pct}%`} />
            <Row k="Processing fee" v={`${inr(o.processing_fee_inr)} (${o.processing_fee_pct}%+GST)`} />
            <Row k={`Interest (~${o.tenure_days}d expected)`} v={inr(o.total_interest_inr)} />
            <Row k="Disbursal" v={o.disbursal_tat} />
          </dl>
          {o.rate_reduced_for_apr_cap && <div className="mt-1 text-[11px] text-slate-500">Lender's pricing: list rate {o.list_apr_pct}% reduced to {o.apr_pct}% to keep the all-in APR within 36%.</div>}
          {o.max_flex_pct !== null && o.max_flex_pct < 15 && <div className="mt-1 text-[11px] text-slate-500">Flex share up to {o.max_flex_pct}% with this lender (APR cap).</div>}
          {o.counter_offer && <div className="mt-1 text-[11px] text-slate-500">{o.counter_offer.text}</div>}
          <button onClick={onView} className="mt-4 rounded-lg bg-navy py-2 text-sm font-semibold text-white hover:bg-navy-2">View KFS & Accept</button>
        </>
      ) : (
        <div className="mt-3 text-xs text-slate-500">Not eligible: {o.ineligible_reason}</div>
      )}
    </div>
  )
}

const Row = ({ k, v }: { k: string; v: string }) => (
  <div className="flex justify-between gap-2"><dt>{k}</dt><dd className="num font-medium text-slate-800">{v}</dd></div>
)
