import { useCallback, useEffect, useState } from 'react'
import {
  Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, ReferenceArea, ReferenceLine,
  ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from 'recharts'
import { AlertOctagon, BarChart3, Database, GitFork, Link2, ShieldAlert, ShieldCheck, TrendingDown, Waves } from 'lucide-react'
import { api, ApiError, inr, inrShort, pct } from '../api/client'
import type { Analysis, AuditResponse, CollectionsRun, FraudGraph, LadderPolicy, MerchantId, NudgeReport, ReviewQueue, Role } from '../api/types'
import { Badge, Card, ErrorBox, Kpi, Spinner } from './ui'
import FraudGraphCanvas from './FraudGraphCanvas'
import { CostCompare, MaxTenureWarning } from './FlexParts'

const money = (v: unknown) => inr(Number(v))
const shortDate = (d: string) => d.slice(5)

export default function RiskUnderwriterView({ analysis, merchantId, role, auditTick, onSwitchRole }: {
  analysis: Analysis; merchantId: MerchantId; role: Role; auditTick: number; onSwitchRole: () => void
}) {
  const a = analysis
  const [graph, setGraph] = useState<FraudGraph | null>(null)
  const [graphErr, setGraphErr] = useState<string | null>(null)
  const [audit, setAudit] = useState<AuditResponse | null>(null)
  const [auditErr, setAuditErr] = useState<string | null>(null)

  const isRisk = role === 'RISK_OFFICER'
  const fmtErr = (e: unknown) => (e instanceof ApiError ? `${e.status}: ${e.message}` : String(e))
  const loadGraph = useCallback(() => {
    setGraph(null); setGraphErr(null)
    api.fraudGraph(merchantId).then(setGraph).catch((e) => setGraphErr(fmtErr(e)))
  }, [merchantId])
  const loadAudit = useCallback(() => {
    setAuditErr(null)
    api.auditLogs().then(setAudit).catch((e) => { setAudit(null); setAuditErr(fmtErr(e)) })
  }, [])

  // As MERCHANT the panels stay locked: the forbidden call runs only when the user clicks the probe button
  useEffect(() => { setGraph(null); setGraphErr(null); if (isRisk) loadGraph() }, [isRisk, loadGraph])
  useEffect(() => { setAudit(null); setAuditErr(null); if (isRisk) loadAudit() }, [isRisk, loadAudit, auditTick])

  const switchBtn = !isRisk && (
    <button onClick={onSwitchRole} className="rounded-lg bg-navy px-3 py-1.5 text-xs font-semibold text-white">Switch to Risk Officer role</button>
  )
  const locked = (probe: () => void, what: string) => (
    <div className="rounded-xl border border-dashed border-slate-300 bg-canvas p-6 text-center text-sm text-slate-600">
      <div className="font-semibold text-navy">🔒 {what} is restricted to the RISK_OFFICER role</div>
      <div className="mt-1 text-xs">The API enforces the X-Role header. Probe it to see the live 403, or switch roles.</div>
      <div className="mt-3 flex justify-center gap-2">
        <button onClick={probe} className="rounded-lg border border-bad/40 px-3 py-1.5 text-xs font-semibold text-bad">Call API as MERCHANT (expect 403)</button>
        {switchBtn}
      </div>
    </div>
  )

  const reasons = [...a.scorecard.reason_codes].sort((x, y) => y.points - x.points)
    .map((r) => ({ ...r, axis: `${r.label}  (${r.points > 0 ? '+' : ''}${r.points})` }))
  const fc = a.forecast
  const cashData = [
    ...fc.history.map((h) => ({ date: h.date, actual: h.actual })),
    ...fc.forecast.map((f) => ({ date: f.date, forecast: f.forecast, band: [f.lower, f.upper] as [number, number] })),
  ]
  const flex = a.flex_edi

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Paytm Risk · NBFC Partner Console</div>
          <h1 className="text-2xl font-bold text-navy">{a.merchant.business}</h1>
          <div className="text-sm text-slate-500">
            {a.merchant.upi} · PAN {a.merchant.pan} · {a.merchant.mobile} · consent {a.consent.hash.slice(0, 12)}…
          </div>
        </div>
        <div className="flex gap-2">
          <Badge tone={a.decision === 'REJECTED_FRAUD' ? 'bad' : a.decision === 'APPROVED_FLEX_EDI' ? 'warn' : 'ok'}>{a.decision.replaceAll('_', ' ')}</Badge>
          <Badge tone="slate">{a.scorecard.model_version}</Badge>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Kpi label="PulseCredit Score" value={a.scorecard.score} sub={`PD ${(a.scorecard.probability_of_default * 100).toFixed(2)}% (×${a.scorecard.pd_calibration_mult} plan ${(a.scorecard.pd_calibrated * 100).toFixed(1)}%) · AUC ${a.scorecard.train_auc} in-sample / ${a.scorecard.holdout_auc} holdout (synthetic)`}
          tone={a.scorecard.score >= 700 ? 'ok' : a.scorecard.score >= 600 ? 'warn' : 'bad'} />
        <Kpi label="Approved Limit" value={a.approved_limit ? inr(a.approved_limit) : 'Blocked'} sub={a.base_apr_pct != null ? `Base APR ${a.base_apr_pct}%` : a.decision} tone={a.approved_limit ? 'navy' : 'bad'} />
        <Kpi label="Circular-Fraud Score" value={`${a.fraud.circular_fraud_score}`} sub={`${a.fraud.cycle_count} loops · ${a.fraud.scc_count} SCCs`}
          tone={a.fraud.is_fraud_flagged ? 'bad' : 'ok'} />
        <Kpi label="14-Day Crunch" value={fc.crunch_detected ? inr(fc.crunch_gap_inr) : 'None'} sub={fc.crunch_detected ? `in ${fc.crunch_in_days} days` : 'stable outlook'}
          tone={fc.crunch_detected ? 'warn' : 'ok'} />
        <Kpi label="Penalties Saved (30d)" value={inr(flex.summary.penalties_saved_inr)} sub={`${flex.summary.fixed_bounces} → ${flex.summary.flex_bounces} bounces`} tone="ok" />
      </div>

      <div className="grid gap-5 xl:grid-cols-5">
        <Card className="xl:col-span-2" title="Explainable scorecard: point attribution" icon={<BarChart3 className="h-4 w-4 text-cyan" />}
          right={<span className="text-[11px] text-slate-400">{a.scorecard.explainer}</span>}>
          <div className="mb-2 text-xs text-slate-500">
            Base <b className="text-navy">{a.scorecard.base_score}</b> + Σ factors = <b className="text-navy">{a.scorecard.score}</b>
          </div>
          <ResponsiveContainer width="100%" height={Math.max(260, reasons.length * 34)}>
            <BarChart data={reasons} layout="vertical" margin={{ left: 8, right: 30 }}>
              <CartesianGrid horizontal={false} stroke="#EEF2F7" />
              <XAxis type="number" tick={{ fontSize: 11 }} />
              <YAxis type="category" dataKey="axis" width={215} tick={{ fontSize: 11, fill: '#334155' }} />
              <ReferenceLine x={0} stroke="#94A3B8" />
              <Tooltip formatter={(v) => [`${Number(v) > 0 ? '+' : ''}${v} pts`, 'Contribution']} />
              <Bar dataKey="points" radius={[3, 3, 3, 3]}>
                {reasons.map((r) => <Cell key={r.feature} fill={r.points >= 0 ? '#10B981' : '#EF4444'} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>

        <Card className="xl:col-span-3" title="Circular-trading fraud graph" icon={<GitFork className="h-4 w-4 text-cyan" />}
          right={graph && (graph.decision === 'BLOCK'
            ? <Badge tone="bad"><ShieldAlert className="h-3.5 w-3.5" /> BLOCK · {graph.circular_fraud_score}/100</Badge>
            : graph.decision === 'REFER'
              ? <Badge tone="warn"><ShieldAlert className="h-3.5 w-3.5" /> REFER to review · {graph.circular_fraud_score}/100</Badge>
              : <Badge tone="ok"><ShieldCheck className="h-3.5 w-3.5" /> Clear · {graph.circular_fraud_score}/100</Badge>)}>
          {graphErr && <ErrorBox error={`RBAC enforced by the API: ${graphErr}`} action={switchBtn} />}
          {!isRisk && !graphErr && locked(loadGraph, 'The fraud graph')}
          {isRisk && !graph && !graphErr && <Spinner label="Building NetworkX money-flow graph…" />}
          {graph && (
            <>
              <div data-testid="fraud-scope" className="mb-2 rounded-lg bg-canvas px-2 py-1 text-[11px] text-slate-600">{graph.data_scope}</div>
              <FraudGraphCanvas nodes={graph.graph.nodes} edges={graph.graph.edges} />
              <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4">
                <Metric k="Reciprocity" v={pct(graph.reciprocity_ratio)} bad={graph.reciprocity_ratio > 0.1} />
                <Metric k="Round amounts" v={pct(graph.round_amount_ratio)} bad={graph.round_amount_ratio > 0.15} />
                <Metric k="Top-5 payer share" v={pct(graph.payer_concentration_index)} bad={graph.payer_concentration_index > 0.35} />
                <Metric k="Loop volume" v={inrShort(graph.loop_volume_inr)} bad={graph.loop_volume_inr > 0} />
              </div>
              {graph.reason_codes.length > 0 && (
                <ul data-testid="fraud-reasons" className="mt-3 space-y-0.5 text-xs text-slate-700">
                  {graph.reason_codes.map((r) => <li key={r.code}><span className="font-mono text-slate-400">{r.code}</span> {r.text}</li>)}
                </ul>
              )}
              <div className="mt-2 text-[11px] text-slate-400">
                {graph.model_version} · CLEAR &lt; {graph.governance.refer_at} ≤ REFER (manual review) · BLOCK ≥ {graph.governance.block_at} with ≥ {graph.governance.block_min_signals} independent signals · {graph.governance.note} · ego-net {graph.compute.ego_nodes} nodes, {graph.compute.ms} ms
              </div>
              {graph.loop_proof.length > 0 && (
                <div className="mt-3 rounded-xl bg-red-50 p-3 text-xs text-red-800">
                  <div className="mb-1 flex items-center gap-1 font-semibold"><AlertOctagon className="h-4 w-4" /> Distinct time-ordered loops through the merchant (masked handles; counterparties unverified)</div>
                  {graph.loop_proof.map((p) => <div key={p} className="font-mono">{p}</div>)}
                </div>
              )}
            </>
          )}
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="90-day cash flow + 14-day dip forecast" icon={<TrendingDown className="h-4 w-4 text-cyan" />}
          right={fc.crunch_detected && fc.crunch_start && fc.crunch_end ? <Badge tone="warn">Crunch {shortDate(fc.crunch_start)} → {shortDate(fc.crunch_end)}</Badge> : <Badge tone="ok">No crunch</Badge>}>
          <ResponsiveContainer width="100%" height={300}>
            <ComposedChart data={cashData} margin={{ left: 4, right: 8 }}>
              <defs>
                <linearGradient id="gAct" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#002970" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="#002970" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#EEF2F7" vertical={false} />
              <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fontSize: 10 }} minTickGap={24} />
              <YAxis tickFormatter={(v) => inrShort(Number(v))} tick={{ fontSize: 10 }} width={56} />
              <Tooltip formatter={(v, n) => [Array.isArray(v) ? `${money(v[0])} – ${money(v[1])}` : money(v), String(n)]} labelFormatter={(l) => String(l)} />
              {fc.crunch_detected && fc.crunch_start && fc.crunch_end && <ReferenceArea x1={fc.crunch_start} x2={fc.crunch_end} fill="#F59E0B" fillOpacity={0.18} stroke="#F59E0B" strokeDasharray="3 3"
                label={{ value: `Gap ${inrShort(fc.crunch_gap_inr)}`, position: 'insideTop', fontSize: 11, fill: '#B45309' }} />}
              <ReferenceLine y={fc.baseline_daily} stroke="#94A3B8" strokeDasharray="4 4" />
              <Area type="monotone" dataKey="actual" name="Daily settlement" stroke="#002970" fill="url(#gAct)" strokeWidth={1.5} />
              <Area type="monotone" dataKey="band" name="Forecast band" stroke="none" fill="#00BAF2" fillOpacity={0.15} />
              <Line type="monotone" dataKey="forecast" name="Forecast" stroke="#00BAF2" strokeWidth={2.5} dot={{ r: 2 }} />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="mt-1 text-xs text-slate-500">{fc.message} · <i>{fc.method}</i></div>
          {fc.backtest && (
            <div data-testid="forecast-backtest" className="mt-1 text-xs text-slate-600">
              Historical accuracy: WAPE {fc.backtest.wape_pct}% over {fc.backtest.origins} rolling 14-day backtests · P10–P90 band covered {fc.backtest.coverage_p10_p90_pct}% of actual days
              {fc.festivals_in_horizon.length > 0 && <> · festivals in horizon: {fc.festivals_in_horizon.join(', ')} (bands widened)</>}
            </div>
          )}
          {fc.committed_outflows.length > 0 && (
            <div className="mt-1 text-[11px] text-slate-500">
              Committed payments: {fc.committed_outflows.map((c) => `${c.date.slice(5)} ${c.payee_masked} ${inr(c.amount)}`).join(' · ')}
              {fc.cash_model && <> · opening cash proxy {inr(fc.cash_model.opening_cash_proxy_inr)}, buffer {inr(fc.cash_model.min_buffer_inr)}</>}
            </div>
          )}
        </Card>

        <Card title="Policy: expected default rate by score band" icon={<BarChart3 className="h-4 w-4 text-cyan" />}
          right={<span className="text-[11px] text-slate-400">Cut-off calibrated to 12% PD · score {a.scorecard.score} · PD {(a.scorecard.probability_of_default * 100).toFixed(1)}%</span>}>
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-500"><th>Score band</th><th>Limit (% of monthly GMV)</th><th>PD at band floor</th></tr></thead>
            <tbody>
              {a.scorecard.pd_bands.map((b) => (
                <tr key={b.band} className={`border-t border-slate-100 ${a.scorecard.score >= b.min_score && !a.scorecard.pd_bands.some((x) => x.min_score > b.min_score && a.scorecard.score >= x.min_score) ? 'bg-cyan/10 font-semibold' : ''}`}>
                  <td className="py-1">{b.band}</td><td>{b.limit_share_pct ? `${b.limit_share_pct}%` : 'Declined'}</td>
                  <td>{b.pd_at_floor_pct == null ? '> 12%' : `${b.pd_at_floor_pct}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card title="Fixed EDI vs AI Flex-EDI: back-test" icon={<Waves className="h-4 w-4 text-cyan" />}
          right={<span title={flex.summary.stress_day_definition}>
            <Badge tone="ok">{inr(flex.summary.penalties_saved_inr)} bounce charges avoided · stress days {flex.summary.fixed_stress_days} → {flex.summary.flex_stress_days} ⓘ</Badge>
          </span>}>
          <div data-testid="backtest-label" className="mb-1 text-xs font-medium text-slate-600">{flex.backtest.label}</div>
          <ResponsiveContainer width="100%" height={300}>
            <ComposedChart data={flex.daily} margin={{ left: 4, right: 8 }}>
              <CartesianGrid stroke="#EEF2F7" vertical={false} />
              <XAxis dataKey="day" tick={{ fontSize: 10 }} />
              <YAxis yAxisId="cash" tickFormatter={(v) => inrShort(Number(v))} tick={{ fontSize: 10 }} width={56}
                label={{ value: 'Settlement', angle: -90, position: 'insideLeft', fontSize: 10, fill: '#94A3B8' }} />
              <YAxis yAxisId="ded" orientation="right" tickFormatter={(v) => inrShort(Number(v))} tick={{ fontSize: 10 }} width={56}
                label={{ value: 'Deduction', angle: 90, position: 'insideRight', fontSize: 10, fill: '#00BAF2' }} />
              <Tooltip formatter={(v, n) => [money(v), String(n)]} labelFormatter={(l) => `Day ${l}`} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar yAxisId="cash" dataKey="settlement" name="Daily UPI settlement (left axis)" fill="#E2E8F0" radius={[3, 3, 0, 0]} />
              <ReferenceLine yAxisId="ded" y={flex.fixed_edi} stroke="#002970" strokeDasharray="5 4" label={{ value: `Fixed EDI ${inr(flex.fixed_edi)}`, fontSize: 10, fill: '#002970', position: 'insideTopRight' }} />
              <Line yAxisId="ded" type="monotone" dataKey="flex_deduction" name="Flex-EDI deduction (right axis)" stroke="#00BAF2" strokeWidth={2.5} dot={false} />
              <Line yAxisId="ded" type="stepAfter" dataKey="fixed_deduction" name="Fixed EDI collected (right axis)" stroke="#002970" strokeWidth={1.5} dot={false} />
              <Scatter yAxisId="ded" dataKey="fixed_bounce_marker" name="Fixed EDI bounce (₹236)" fill="#EF4444" shape="cross" />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="mt-2 grid grid-cols-4 gap-2">
            <Metric k="Fixed bounces (30d)" v={String(flex.summary.fixed_bounces)} bad={flex.summary.fixed_bounces > 0} />
            <Metric k="Flex bounces (30d)" v={String(flex.summary.flex_bounces)} bad={flex.summary.flex_bounces > 0} />
            <Metric k="Stress days Fixed / Flex" v={`${flex.summary.fixed_stress_days} / ${flex.summary.flex_stress_days}`} title={flex.summary.stress_day_definition} />
            <Metric k="Days to repay Fixed / Flex" v={`${flex.summary.fixed_days_to_repay} / ${flex.summary.flex_days_to_repay}`} />
          </div>
          <MaxTenureWarning m={flex.max_tenure} />
          <CostCompare c={flex.cost_comparison} compact />
          <div className="mt-2 text-[11px] text-slate-400">
            {flex.summary.stress_day_definition} {flex.backtest.fixed_model_note} Flex {flex.inputs.flex_pct}% · {inr(flex.inputs.principal)} at {flex.inputs.apr_pct}% p.a.
          </div>
          <FlexRiskPanel a={a} merchantId={merchantId} isRisk={isRisk} />
          {flex.hypothetical && <div className="mt-2 text-xs text-slate-500">Hypothetical ₹50,000 loan for illustration only (APR clamped to the 36% product maximum); the merchant is not eligible.</div>}
        </Card>
      </div>

      {isRisk && <ReviewQueuePanel tick={auditTick} onResolved={loadAudit} />}
      {isRisk && <LadderPolicyAndDemo merchantId={merchantId} onChanged={loadAudit} />}

      <Card title="Immutable audit trail & DPDP consent ledger" icon={<Database className="h-4 w-4 text-cyan" />}
        right={audit && (audit.chain.valid
          ? <Badge tone="ok"><Link2 className="h-3.5 w-3.5" /> Hash chain verified · {audit.chain.rows} rows</Badge>
          : <Badge tone="bad">Chain broken at row {audit.chain.broken_at_id}</Badge>)}>
        {auditErr && <ErrorBox error={`RBAC enforced by the API: ${auditErr}`} action={switchBtn} />}
        {!isRisk && !auditErr && locked(loadAudit, 'The audit trail')}
        {audit && <AnchorBar />}
        {audit && (
          <div className="grid gap-5 xl:grid-cols-3">
            <div className="overflow-x-auto xl:col-span-2">
              <table className="w-full text-left text-xs">
                <thead className="text-[11px] uppercase text-slate-500">
                  <tr className="border-b border-slate-200">
                    <th className="py-2 pr-2">Time</th><th className="pr-2">Event</th><th className="pr-2">Subject (masked)</th>
                    <th className="pr-2">Score</th><th className="pr-2">Decision</th><th className="pr-2">Consent hash</th><th>Row hash</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.logs.slice(0, 14).map((r) => (
                    <tr key={r.id} className="border-b border-slate-100 align-top" title={r.reason_codes.join('\n')}>
                      <td className="num py-1.5 pr-2 text-slate-500">{new Date(r.created_at).toLocaleTimeString('en-IN')}</td>
                      <td className="pr-2 font-medium text-navy">{r.event_type}</td>
                      <td className="pr-2 font-mono">{r.subject}</td>
                      <td className="num pr-2">{r.score ?? '—'}</td>
                      <td className="pr-2">{r.decision ?? '—'}</td>
                      <td className="pr-2 font-mono text-slate-500">{r.consent_hash ? r.consent_hash.slice(0, 10) + '…' : '—'}</td>
                      <td className="font-mono text-slate-400">{r.row_hash.slice(0, 10)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <div className="mb-2 text-xs font-semibold uppercase text-slate-500">Consent ledger (SQLite)</div>
              <ul className="space-y-1.5 text-xs">
                {audit.consents.slice(0, 10).map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-2 rounded-lg bg-canvas px-2.5 py-1.5">
                    <span className="font-medium text-slate-700">{c.subject_id}</span>
                    <Badge tone={c.status === 'GRANTED' ? 'ok' : 'bad'}>{c.status}</Badge>
                    <span className="font-mono text-slate-400">{c.consent_hash.slice(0, 8)}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}

function Metric({ k, v, bad, title }: { k: string; v: string; bad?: boolean; title?: string }) {
  return (
    <div className="rounded-lg bg-canvas px-3 py-2" title={title}>
      <div className="text-[10px] font-semibold uppercase text-slate-500">{k}</div>
      <div className={`num text-sm font-bold ${bad ? 'text-bad' : 'text-navy'}`}>{v}</div>
    </div>
  )
}

function FlexRiskPanel({ a, merchantId, isRisk }: { a: Analysis; merchantId: MerchantId; isRisk: boolean }) {
  const f = a.flex_edi
  const o = f.risk.out_of_sample
  const el = f.risk.expected_loss
  const h = f.data_hygiene
  const [run, setRun] = useState<CollectionsRun | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { setRun(null); setErr(null) }, [merchantId])
  const go = () => api.flexCollections(merchantId).then(setRun).catch((e) => setErr(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)))
  return (
    <div data-testid="flex-risk" className="mt-3 rounded-xl border border-slate-200 p-3 text-xs">
      <div className="mb-1.5 font-semibold text-navy">Risk view: calibration, out-of-sample, expected loss</div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Metric k={`Stress guard (sales ×${f.calibration.haircut})`} v={`${f.calibration.stressed_days} days${f.calibration.stressed_hits_max ? ' · hits max' : ''}`} />
        <Metric k={o ? `Out-of-sample (${o.train_days} → ${o.test_days})` : 'Out-of-sample'} v={o ? `${o.predicted_days} → ${o.realised_days} days` : 'history < 75 days'} bad={!!o?.realised_hits_max} />
        <Metric k="P(balance left at day 180)" v={`${(el.p_residual_at_max * 100).toFixed(1)}%`} bad={el.p_residual_at_max > 0.05} />
        <Metric k={`Expected loss (LGD ${el.lgd_assumed * 100}%)`} v={`${inr(el.expected_loss_inr)} · ${el.expected_loss_pct_of_principal}%`} />
      </div>
      {o?.realised_hits_max && (
        <div className="mt-2 rounded-lg bg-amber-50 px-2 py-1 text-amber-900">
          Calibrated on days 1–60 ({o.flex_pct}%), the loan would NOT repay on the unseen days 61–90 within the max: seasonal risk the stress guard (sales −20%) is there to catch.
        </div>
      )}
      <div className="mt-1.5 text-[11px] text-slate-500">
        Expected loss: {el.paths} seeded {el.block_days}-day block-bootstrap paths of this merchant's history. Data hygiene before replay: {h.history_days} days used,
        {' '}{h.duplicates_removed} duplicates removed{h.dedupe_key ? '' : ' (no UTR ids in this feed: dedupe skipped)'}, {inr(h.refunds_netted_inr)} refunds netted, {h.outage_days_excluded} outage days excluded{h.thin_history ? ', thin history (30% haircut)' : ''}.
      </div>
      <div className="mt-2 flex items-center gap-2">
        <button onClick={go} disabled={!isRisk} className="rounded-lg bg-navy px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40">
          Run modelled T+1 collections (last 30 days)
        </button>
        {!isRisk && <span className="text-slate-400">RISK_OFFICER only</span>}
        {err && <span className="text-bad">{err}</span>}
      </div>
      {run && (
        <div data-testid="collections-result" className="mt-2 text-slate-600">
          {run.batches} payout batches · ledger: {run.ledger.inserted} new, {run.ledger.duplicates_ignored} duplicates ignored (idempotent merchant+date key) ·
          {' '}{run.events.length} backup-mandate trigger(s) · {run.diversion_alert_days} sales-diversion alert day(s) · outstanding {inr(run.outstanding_inr, 2)}
          {run.diversion_alerts[0] && <div className="text-amber-800">Diversion: as of {run.diversion_alerts[0].as_of}, sales −{run.diversion_alerts[0].drop_pct}% vs baseline while active.</div>}
          <div className="text-[11px] text-slate-400">{run.modelled}</div>
        </div>
      )}
    </div>
  )
}

function ReviewQueuePanel({ tick, onResolved }: { tick: number; onResolved: () => void }) {
  const [q, setQ] = useState<ReviewQueue | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [notes, setNotes] = useState<Record<number, string>>({})
  const load = useCallback(() => {
    api.reviewQueue().then((r) => { setQ(r); setErr(null) }).catch((e) => setErr(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)))
  }, [])
  useEffect(load, [load, tick])
  const resolve = (id: number, outcome: 'CLEAR' | 'DECLINE') =>
    api.resolveReview(id, outcome, notes[id] ?? '').then(() => { load(); onResolved() })
      .catch((e) => setErr(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)))
  return (
    <Card title="Fraud review queue (REFER cases)" icon={<ShieldAlert className="h-4 w-4 text-warn" />}
      right={q && <Badge tone={q.sla_breached_open ? 'bad' : 'slate'}>{q.open} open · SLA {q.sla_working_days} working days · {q.sla_breached_open} overdue</Badge>}>
      {err && <ErrorBox error={err} />}
      {q && (
        <div data-testid="review-stats" className="mb-2 grid grid-cols-2 gap-2 md:grid-cols-4" title={q.stats.definition}>
          <Metric k="Referral rate" v={q.stats.referral_rate_pct === null ? 'n/a' : `${q.stats.referral_rate_pct}% (${q.stats.referrals}/${q.stats.merchants_decided})`} />
          <Metric k="Resolved / open" v={`${q.stats.resolved} / ${q.stats.open}`} />
          <Metric k="% cleared" v={q.stats.cleared_pct === null ? 'n/a' : `${q.stats.cleared_pct}%`} />
          <Metric k="Median time to resolve" v={q.stats.median_hours_to_resolve === null ? 'n/a' : `${q.stats.median_hours_to_resolve} h`} />
        </div>
      )}
      {q && q.cases.length === 0 && <div className="text-sm text-slate-500">No cases. REFER decisions from the fraud graph land here for a human decision.</div>}
      {q && q.cases.length > 0 && (
        <table data-testid="review-queue" className="w-full text-left text-xs">
          <thead className="text-[11px] uppercase text-slate-500"><tr className="border-b border-slate-200">
            <th className="py-1.5">Case</th><th>Merchant (masked)</th><th>Score</th><th>Reason codes</th><th>Due</th><th>Status / outcome</th>
          </tr></thead>
          <tbody>
            {q.cases.slice(0, 10).map((c) => (
              <tr key={c.id} className="border-b border-slate-100 align-top">
                <td className="py-1.5 font-mono">#{c.id}</td>
                <td className="font-mono">{c.subject}</td>
                <td className="num">{c.score}</td>
                <td className="max-w-xs">{c.reason_codes.map((r) => <div key={r}>{r}</div>)}</td>
                <td className={c.sla_breached ? 'font-semibold text-bad' : ''}>{c.due_at.slice(0, 10)}{c.sla_breached ? ' (overdue)' : ''}<div className="text-slate-400">{c.age_hours} h old</div></td>
                <td>
                  {c.status === 'OPEN' ? (
                    <div className="space-y-1">
                      <input value={notes[c.id] ?? ''} onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })}
                        placeholder="Reviewer note (min 10 chars)" aria-label={`Note for case ${c.id}`}
                        className="w-48 rounded border border-slate-200 px-1.5 py-1" />
                      <div className="flex gap-1">
                        <button onClick={() => resolve(c.id, 'CLEAR')} disabled={(notes[c.id] ?? '').length < 10}
                          className="rounded bg-ok px-2 py-0.5 font-semibold text-white disabled:opacity-40">Clear</button>
                        <button onClick={() => resolve(c.id, 'DECLINE')} disabled={(notes[c.id] ?? '').length < 10}
                          className="rounded bg-bad px-2 py-0.5 font-semibold text-white disabled:opacity-40">Decline</button>
                      </div>
                    </div>
                  ) : (
                    <div><Badge tone={c.outcome === 'CLEAR' ? 'ok' : 'bad'}>{c.outcome}</Badge>
                      <div className="text-slate-500">{c.reviewer} · {c.resolved_at?.slice(0, 10)}</div>
                      <div className="text-slate-500">{c.note}</div></div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="mt-2 text-[11px] text-slate-400">Outcomes are stored as labels for validating the fraud-graph weights (roadmap: precision/recall, REFER-rate drift).</div>
      <NudgeOutcomes tick={tick} />
    </Card>
  )
}

function NudgeOutcomes({ tick }: { tick: number }) {
  const [r, setR] = useState<NudgeReport | null>(null)
  useEffect(() => { api.nudgeReport().then(setR).catch(() => setR(null)) }, [tick])
  if (!r) return null
  return (
    <div data-testid="nudge-outcomes" className="mt-3 border-t border-slate-100 pt-2 text-xs text-slate-600" title={r.definition}>
      Proactive-offer nudges: {r.sent} scheduled · take-up {r.take_up_rate === null ? 'n/a' : `${(r.take_up_rate * 100).toFixed(0)}%`}
      {' '}· crunch precision {r.crunch_precision === null ? 'n/a (no judged outcomes yet)' : `${(r.crunch_precision * 100).toFixed(0)}% of ${r.judged} judged`}
    </div>
  )
}

function AnchorBar() {
  const [msg, setMsg] = useState<string | null>(null)
  const run = async (sign: boolean) => {
    try {
      if (sign) await api.auditCheckpoint()
      const v = await api.auditVerify()
      setMsg(`${v.anchored ? 'Anchored' : v.checkpoint ? 'NOT anchored' : 'No checkpoint yet'}${v.checkpoint ? ` to checkpoint at row ${v.checkpoint.rows} (${v.checkpoint.at.slice(0, 19)})` : ''} · ${v.storage}`)
    } catch (e) { setMsg(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e)) }
  }
  return (
    <div data-testid="audit-anchor" className="mb-3 flex flex-wrap items-center gap-2 rounded-lg bg-canvas px-3 py-2 text-xs text-slate-600">
      <button onClick={() => run(true)} className="rounded bg-navy px-2 py-1 font-semibold text-white">Sign checkpoint</button>
      <button onClick={() => run(false)} className="rounded bg-white px-2 py-1 font-semibold text-navy ring-1 ring-slate-200">Verify anchor</button>
      <span>{msg ?? 'HMAC-signed chain-head checkpoints → WORM-STUB file (production: S3 Object Lock, separate account).'}</span>
    </div>
  )
}

function LadderPolicyAndDemo({ merchantId, onChanged }: { merchantId: MerchantId; onChanged: () => void }) {
  const [p, setP] = useState<LadderPolicy | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { api.ladderPolicy().then(setP).catch(() => setP(null)) }, [])
  const toggle = (on: boolean) => api.demoForceReview(merchantId, on)
    .then(() => { setMsg(on ? `${merchantId} sent to the review queue (demo). Re-open the Merchant tab to see the under-review card.` : 'Demo review cleared.'); onChanged() })
    .catch((e) => setMsg(e instanceof ApiError ? e.message : String(e)))
  return (
    <Card title="Credit Limit Ladder policy" icon={<BarChart3 className="h-4 w-4 text-cyan" />}
      right={<div className="flex gap-1 text-xs">
        <button data-testid="demo-review-on" onClick={() => toggle(true)} className="rounded bg-amber-500 px-2 py-1 font-semibold text-white">Demo: send to review</button>
        <button data-testid="demo-review-off" onClick={() => toggle(false)} className="rounded bg-canvas px-2 py-1 font-semibold text-slate-600">Clear demo review</button>
      </div>}>
      {msg && <div className="mb-2 text-xs text-slate-600">{msg}</div>}
      {p && (
        <table data-testid="ladder-policy" className="w-full text-left text-xs">
          <thead className="text-[11px] uppercase text-slate-500"><tr><th>Rung</th><th>Score band (amount = band share × min(90d avg, 30d run-rate))</th><th>On-time weeks</th><th>Soundbox active /30</th><th>Sales growth</th></tr></thead>
          <tbody>{p.rungs.map((r) => (
            <tr key={r.rung} className="border-t border-slate-100"><td className="py-1 font-semibold">{r.name}</td><td>{r.score_band}</td><td>{r.on_time_weeks || '—'}</td>
              <td>{r.soundbox_active_min_of_30 || '—'}</td><td>{r.gmv_growth_min_pct === null ? '—' : `≥ ${r.gmv_growth_min_pct}% (${r.growth_note})`}</td></tr>))}
          </tbody>
        </table>
      )}
      <div className="mt-2 text-[11px] text-slate-500">On-time week = Flex collected ≥ 95% of what was due on that week's actual sales (Trust Charter: a slow week is never missed). Caps: band share ≤ 38% × min(90-day average, 30-day run-rate); ₹5 lakh; Flex affordability on 20%-lower sales; Paytm net ≥ 0 under the F8 CFO plan. Pause (progress saved) on any forecast crunch, run-rate more than 20% below the 90-day average, fraud review, or a recent deduction failure. Downgrade one rung only on real failures (2+ deduction failures in 8 weeks, bureau 90+ DPD, confirmed diversion); it applies to the next draw only. Growth is not used for seasonal merchants.</div>
    </Card>
  )
}
