import { AlertTriangle, ShieldCheck } from 'lucide-react'
import { inr } from '../api/client'
import type { CharterItem, CostComparison, MaxTenure, Scenario } from '../api/types'

/** Side-by-side total cost, Fixed EDI vs Flex-EDI, straight from the engine's cost_comparison. */
export function CostCompare({ c, compact }: { c: CostComparison; compact?: boolean }) {
  const rows: [string, (s: CostComparison['fixed'] | CostComparison['flex']) => string][] = [
    ['Principal', (s) => inr(s.principal)],
    ['Interest (for actual days)', (s) => inr(s.interest, 2)],
    ['Expected bounce charges', (s) => `${inr(s.expected_bounce_charges)}${s.expected_bounces ? ` (${s.expected_bounces} × ₹236)` : ''}`],
    ['Total cost', (s) => inr(s.total, 2)],
    ['Days to repay', (s) => `${s.days_to_repay} days`],
  ]
  const saves = c.flex_saves_inr
  return (
    <div data-testid="cost-compare" className={compact ? 'mt-3' : 'mt-4'}>
      <table className="w-full text-left text-xs">
        <thead className="text-[11px] uppercase text-slate-500">
          <tr className="border-b border-slate-200"><th className="py-1.5">Total cost</th><th>Fixed EDI</th><th>Flex-EDI</th></tr>
        </thead>
        <tbody>
          {rows.map(([k, f]) => (
            <tr key={k} className={`border-b border-slate-100 ${k === 'Total cost' ? 'font-bold text-navy' : 'text-slate-700'}`}>
              <td className="py-1">{k}</td><td className="num">{f(c.fixed)}</td><td className="num">{f(c.flex)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className={`mt-1.5 text-xs font-semibold ${saves >= 0 ? 'text-ok' : 'text-bad'}`}>
        {saves >= 0 ? `Flex costs ${inr(saves, 2)} less in total` : `Flex costs ${inr(-saves, 2)} more in total`}
        {' '}= interest {c.interest_difference_inr > 0 ? '+' : ''}{inr(c.interest_difference_inr, 2)} for Flex, bounce charges avoided {inr(c.bounce_charges_avoided_inr)}
      </div>
      <div className="text-xs text-slate-600">{c.headline}</div>
      <div data-testid="buffer-sensitivity" className="mt-1 rounded-lg bg-canvas px-2 py-1 text-[11px] text-slate-600">
        Sensitivity: {c.sensitivity_bank_buffer.text}
      </div>
      <div className="text-[11px] text-slate-400">{c.basis}</div>
    </div>
  )
}

export function MaxTenureWarning({ m }: { m: MaxTenure }) {
  if (!m.hits_max_tenure) return null
  return (
    <div role="alert" data-testid="max-tenure-warning" className="mt-3 flex gap-2 rounded-xl border border-warn/40 bg-amber-50 p-3 text-xs text-amber-900">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
      <div>
        <b>Not repaid within the {m.max_days}-day maximum at this %.</b> {inr(m.residual_inr, 2)} would remain on day {m.max_days} and
        convert to a fixed EDI of <b>{inr(m.conversion_edi_inr, 2)}/day for {m.conversion_days} days</b> ({inr(m.conversion_interest_inr, 2)} extra
        interest, included in the total above). Move the slider up to avoid this.
      </div>
    </div>
  )
}

export function TrustCharter({ items, title = 'Flex-EDI Trust Charter' }: { items: CharterItem[]; title?: string }) {
  return (
    <div data-testid="trust-charter">
      <div className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-navy">
        <ShieldCheck className="h-4 w-4 text-ok" /> {title}
        <span className="text-[11px] font-normal text-slate-400">· each promise checked against your own schedule</span>
      </div>
      <ul className="grid gap-2 md:grid-cols-2">
        {items.map((c) => (
          <li key={c.id} className="rounded-xl border border-slate-200 bg-white p-2.5">
            <div className="flex items-center gap-1.5 text-[13px] font-semibold text-slate-800">
              <span className={c.verified ? 'text-ok' : 'text-bad'}>{c.verified ? '✔' : '✖'}</span> {c.title}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">{c.detail}</div>
            <div className="num mt-1 text-[11px] text-cyan-700">Proof: {c.proof}</div>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function ScenarioTable({ rows }: { rows: Scenario[] }) {
  return (
    <table data-testid="scenarios" className="w-full text-left text-xs">
      <thead className="text-[11px] uppercase text-slate-500"><tr className="border-b border-slate-200">
        <th className="py-1">Scenario</th><th>Total payable</th><th>Days</th><th>Interest</th>{rows[0]?.apr_all_in_pct !== undefined && <th>APR (all-in)</th>}
      </tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.scenario} className="border-b border-slate-100">
          <td className="py-1">{r.scenario}</td><td className="num font-semibold">{inr(r.total_inr, 2)}</td><td className="num">{r.days}</td>
          <td className="num">{inr(r.interest_inr, 2)}</td>{r.apr_all_in_pct !== undefined && <td className="num">{r.apr_all_in_pct}%</td>}
        </tr>))}</tbody>
    </table>
  )
}
