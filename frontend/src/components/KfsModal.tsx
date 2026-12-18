import { useEffect, useState, type ReactNode } from 'react'
import { CheckCircle2, Download, FileText, Printer, X } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { Kfs, KfsAcceptResult, LenderId, MerchantId } from '../api/types'
import { Spinner } from './ui'
import { CostCompare, ScenarioTable, TrustCharter } from './FlexParts'

export default function KfsModal({ merchantId, lenderId, flexPct, onClose, onAccepted }: {
  merchantId: MerchantId; lenderId: LenderId; flexPct: number; onClose: () => void; onAccepted: () => void
}) {
  const [kfs, setKfs] = useState<Kfs | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [ack, setAck] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<KfsAcceptResult | null>(null)

  useEffect(() => {
    api.kfs(merchantId, lenderId, flexPct).then(setKfs).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }, [merchantId, lenderId, flexPct])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const accept = async () => {
    setBusy(true)
    try {
      setDone(await api.acceptKfs(merchantId, lenderId, flexPct, ack))
      onAccepted()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const download = () => {
    if (!kfs) return
    const blob = new Blob([JSON.stringify(kfs, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${kfs.kfs_id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-navy/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="card my-6 w-full max-w-3xl" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="no-print flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div className="flex items-center gap-2 font-semibold text-navy"><FileText className="h-5 w-5 text-cyan" /> Key Fact Statement</div>
          <div className="flex items-center gap-2">
            <button onClick={() => window.print()} disabled={!kfs} className="flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"><Printer className="h-4 w-4" /> Print</button>
            <button onClick={download} disabled={!kfs} className="flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"><Download className="h-4 w-4" /> JSON</button>
            <button onClick={onClose} className="rounded-lg p-1.5 hover:bg-slate-100" aria-label="Close"><X className="h-5 w-5" /></button>
          </div>
        </div>

        {!kfs && !err && <Spinner label="Generating the RBI-format KFS…" />}
        {err && <div className="m-6 rounded-lg bg-red-50 p-4 text-sm text-red-700">{err}</div>}

        {kfs && (
          <div id="kfs-print" className="px-6 py-5 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="text-lg font-bold text-navy">{kfs.lender.name}</div>
                <div className="text-xs text-slate-500">{kfs.lender.registration} · {kfs.lender.type}</div>
                <div className="mt-1 text-xs text-slate-500">LSP: {kfs.lsp.name}</div>
              </div>
              <div className="text-right text-xs text-slate-500">
                <div className="font-mono font-semibold text-navy">{kfs.kfs_id}</div>
                <div>Generated {kfs.generated_on}</div>
              </div>
            </div>
            <div className="mt-1 text-[11px] italic text-slate-400">{kfs.regulatory_basis}</div>

            <Section title="A. Loan details">
              <Grid rows={[
                ['Borrower', `${kfs.borrower.name} · ${kfs.borrower.business ?? ''} · ${kfs.borrower.upi}`],
                ['Loan type', kfs.loan.type],
                ['Sanctioned principal', inr(kfs.loan.principal_inr)],
                ['Nominal interest rate', `${kfs.loan.nominal_interest_rate_pct}% p.a.`],
                ['Annual Percentage Rate (APR, all-inclusive)', `${kfs.loan.annual_percentage_rate_pct}%`],
                ['Tenure', kfs.loan.hits_max_tenure
                  ? `Not repaid within the ${kfs.loan.max_tenure_days}-day maximum at this %: ${inr(kfs.loan.max_tenure_conversion.residual_inr, 2)} converts to a fixed EDI of ${inr(kfs.loan.max_tenure_conversion.conversion_edi_inr, 2)}/day for ${kfs.loan.max_tenure_conversion.conversion_days} days (total ${kfs.loan.expected_tenure_days} days)`
                  : `Expected ${kfs.loan.expected_tenure_days} days · max ${kfs.loan.max_tenure_days} days`],
                ['Tenure basis', kfs.loan.tenure_note],
                ['Processing fee', `${inr(kfs.loan.processing_fee_inr, 2)} (${kfs.loan.processing_fee_note})`],
                ['Total interest', inr(kfs.loan.total_interest_inr, 2)],
                ['Total amount payable', inr(kfs.loan.total_amount_payable_inr, 2)],
                ['Net amount disbursed', inr(kfs.loan.net_disbursed_inr, 2)],
              ]} highlight={['Annual Percentage Rate (APR, all-inclusive)', 'Total amount payable']} />
            </Section>
            <Section title="B. Repayment: Flex-EDI">
              <Grid rows={[
                ['Mode', kfs.repayment.mode],
                ['Revenue share', `${kfs.repayment.flex_edi_pct}% of daily settlement`],
                ['Carry trigger / daily cap', `${inr(kfs.repayment.carry_trigger_inr)} / ${inr(kfs.repayment.daily_cap_inr)}`],
                ['Carry-forward formula', kfs.repayment.carry_forward_clause],
                ['Settlement basis', kfs.repayment.settlement_basis],
                ['Backup mandate', kfs.repayment.backup_mandate],
                ['Zero-sales day', kfs.repayment.no_sales_day],
                ['Slow day (below floor)', kfs.repayment.slow_day_rule],
                ['Max share of a day\'s sales', `${kfs.repayment.max_share_of_daily_sales_pct}%`],
                ['Average daily deduction', `${inr(kfs.repayment.avg_daily_deduction_inr, 2)} (fixed-EDI equivalent ${inr(kfs.repayment.fixed_edi_equivalent_inr, 2)})`],
                ['Prepayment', kfs.repayment.prepayment],
              ]} />
            </Section>
            <Section title="B2. Total cost: Fixed EDI vs Flex-EDI (same lender, same principal and rate)">
              <CostCompare c={kfs.loan.cost_vs_fixed_edi} compact />
            </Section>
            <Section title="B2a. Cost scenarios (your cost depends on future sales)">
              <ScenarioTable rows={kfs.loan.scenarios} />
              <div className="mt-1 text-[11px] text-slate-500">{kfs.loan.scenario_note}</div>
            </Section>
            <Section title="Annex: indicative repayment schedule (weekly)">
              <div className="mb-1 text-[11px] text-slate-500">{kfs.repayment_schedule_annex.basis}</div>
              <div className="max-h-48 overflow-y-auto">
                <table data-testid="schedule" className="w-full text-left text-xs">
                  <thead className="text-[11px] uppercase text-slate-500"><tr><th>Week</th><th>Days</th><th>Expected deduction</th><th>Balance after</th></tr></thead>
                  <tbody>{kfs.repayment_schedule_annex.weeks.map((w) => (
                    <tr key={w.week} className="border-t border-slate-100"><td>{w.week}</td><td>{w.days}</td>
                      <td className="num">{inr(w.expected_deduction_inr, 2)}{w.note ? ` (${w.note})` : ''}</td><td className="num">{inr(w.balance_after_inr, 2)}</td></tr>))}
                  </tbody>
                </table>
              </div>
            </Section>
            <Section title="B3. Trust Charter (binding terms of this loan)">
              <TrustCharter items={kfs.trust_charter} title="Flex-EDI Trust Charter" />
            </Section>
            <Section title="C. Charges">
              <Grid rows={[['Penal charges', kfs.charges.penal_charges], ['Other charges', kfs.charges.other_charges]]} />
            </Section>
            <Section title="D. Borrower protections">
              <Grid rows={[
                [`Cooling-off / look-up (${kfs.cooling_off.period_days} days)`, kfs.cooling_off.text],
                ['Disbursal', `${kfs.disbursal.direct_bank_to_bank ? '✔ Direct bank-to-bank. ' : ''}${kfs.disbursal.text}`],
                ['Data privacy', kfs.data_privacy],
              ]} />
            </Section>
            <Section title="E. Grievance redressal">
              <Grid rows={[
                ['Lender nodal officer', `${kfs.grievance_redressal.nodal_officer_lender.name} · ${kfs.grievance_redressal.nodal_officer_lender.email} · ${kfs.grievance_redressal.nodal_officer_lender.phone}`],
                ['LSP nodal officer', `${kfs.grievance_redressal.nodal_officer_lsp.name} · ${kfs.grievance_redressal.nodal_officer_lsp.email} · ${kfs.grievance_redressal.nodal_officer_lsp.phone}`],
                ['Escalation', kfs.grievance_redressal.escalation],
              ]} />
            </Section>

            <div className="no-print mt-5 border-t border-slate-100 pt-4">
              {done ? (
                <div className="flex items-start gap-3 rounded-xl bg-emerald-50 p-4 text-emerald-800">
                  <CheckCircle2 className="mt-0.5 h-5 w-5 text-ok" />
                  <div>
                    <div className="font-semibold">Loan sanctioned · {done.decision_id}</div>
                    <div className="text-sm">{done.message}</div>
                    <div className="mt-1 text-xs">Written to the tamper-evident audit log. You can still exit at zero penalty during the cooling-off period.</div>
                  </div>
                </div>
              ) : (
                <>
                  <label className="flex cursor-pointer items-start gap-3 rounded-xl bg-canvas p-3">
                    <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5 h-4 w-4 accent-[#002970]" />
                    <span className="text-sm text-slate-700">
                      I have read this Key Fact Statement. I understand the <b>3-day cooling-off period</b>, during which I can exit by repaying the
                      principal and pro-rata interest with <b>no penalty</b>.
                    </span>
                  </label>
                  <button onClick={accept} disabled={!ack || busy}
                    className="mt-3 w-full rounded-xl bg-navy py-3 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">
                    {busy ? 'Sanctioning…' : `Accept & get ${inr(kfs.loan.net_disbursed_inr)} in your bank account`}
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mt-4">
      <div className="mb-1.5 text-xs font-bold uppercase tracking-wide text-navy">{title}</div>
      {children}
    </div>
  )
}

function Grid({ rows, highlight = [] }: { rows: [string, string][]; highlight?: string[] }) {
  return (
    <table className="w-full border-collapse overflow-hidden rounded-lg text-[13px]">
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k} className={`border-b border-slate-100 ${highlight.includes(k) ? 'bg-sky-50/70 font-semibold' : ''}`}>
            <td className="w-[38%] py-1.5 pr-3 align-top text-slate-500">{k}</td>
            <td className="num py-1.5 text-slate-800">{v}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
