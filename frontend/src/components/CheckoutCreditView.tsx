import { useCallback, useEffect, useRef, useState } from 'react'
import { CheckCircle2, FileText, Hospital, Lock, Plane, RotateCcw, ShieldCheck, Timer, XCircle, Zap } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { CheckoutAcceptResult, CheckoutCategory, CheckoutOffer, CheckoutPreapproved, CheckoutResult, ConsentStatus } from '../api/types'
import { Badge, Card, ErrorBox } from './ui'

// The only frontend constants: the bill presets the user is trying to pay. Balance, line and every number come from the API.
const BILLS: { cat: CheckoutCategory; amount: number; title: string; tile: string; hint: string; sub: string; icon: typeof Zap }[] = [
  { cat: 'Electricity Bill', amount: 12000, title: 'BESCOM Electricity', tile: 'BESCOM disconnection notice', hint: 'shortfall → credit', sub: 'Urgent: disconnection notice, due today', icon: Zap },
  { cat: 'Flight Booking', amount: 15500, title: 'BLR → DEL · IndiGo 6E-2134', tile: 'Emergency flight BLR → DEL', hint: 'tests exposure after step 1', sub: 'Family emergency travel, departs tonight', icon: Plane },
  { cat: 'Hospital', amount: 20000, title: 'Manipal Hospital Deposit', tile: 'Hospital admission deposit', hint: 'tests affordability (FOIR) and the line cap after earlier loans', sub: 'Emergency admission advance', icon: Hospital },
  { cat: 'Electricity Bill', amount: 1850, title: 'BESCOM · routine monthly bill', tile: 'Routine BESCOM bill', hint: 'covered by balance · no credit', sub: 'Routine bill, balance is enough', icon: Zap },
]

const KFS_LABELS: Record<string, string> = {
  lender: 'Lender', credit_amount_inr: 'Credit amount', paid_from_your_balance_today_inr: 'Paid from your balance today',
  processing_fee_inr: 'Processing fee (one-time)', interest_inr: 'Interest', all_in_apr_pct: 'All-in APR',
  apr_basis: 'APR basis', total_cost_of_credit_inr: 'Total cost of credit', repayment_schedule: 'Repayment schedule',
  penal_charges: 'Penal charges', cooling_off: 'Cooling-off / look-up', disbursal: 'Disbursal', disbursal_basis: 'Disbursal basis', mandate: 'UPI-Autopay mandate', cic_reporting: 'Credit bureau reporting', grievance: 'Grievance redressal',
}
const fmtKfs = (k: string, v: string | number) =>
  typeof v === 'number' ? (k.endsWith('_pct') ? `${v}%` : inr(v, 2)) : v

export default function CheckoutCreditView({ consent, onConsent }: { consent: ConsentStatus | null; onConsent: (c: ConsentStatus) => void }) {
  const [sel, setSel] = useState(0)
  const [pre, setPre] = useState<CheckoutPreapproved | null>(null)
  const [res, setRes] = useState<CheckoutResult | null>(null)
  const [split, setSplit] = useState(3)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [kfsOpen, setKfsOpen] = useState(false)
  const [ack, setAck] = useState(false)
  const [loan, setLoan] = useState<CheckoutAcceptResult | null>(null)
  const [rtt, setRtt] = useState<number | null>(null)
  const reqId = useRef(0)
  const idemKey = useRef('')
  const bill = BILLS[sel]

  const loadPre = useCallback(() => api.checkoutPreapproved().then(setPre).catch((e) => setErr(e instanceof ApiError ? e.message : String(e))), [])

  useEffect(() => { if (consent?.active) loadPre(); else { setPre(null); setRes(null) } }, [consent?.active, loadPre])

  // Proactive: as soon as the checkout opens (or the bill changes) and the line is known, the offer is fetched. No "apply" tap.
  useEffect(() => {
    if (!consent?.active || !pre) return
    const id = ++reqId.current
    const t = performance.now()
    setBusy(true); setErr(null); setKfsOpen(false); setAck(false)
    api.checkout(bill.cat, bill.amount, split)
      .then((r) => { if (id === reqId.current) { setRes(r); setRtt(Math.round(performance.now() - t)) } })
      .catch((e) => { if (id === reqId.current) { setRes(null); setErr(e instanceof ApiError ? e.message : String(e)) } })
      .finally(() => { if (id === reqId.current) setBusy(false) })
  }, [sel, split, consent?.active, pre, bill.cat, bill.amount])

  const pick = (i: number) => { setSel(i); setSplit(3); setLoan(null); idemKey.current = '' }
  const grant = async () => onConsent(await api.toggleConsent('consumer_arjun', 'grant'))
  const offer: CheckoutOffer | null = res?.offer ?? null

  const accept = async () => {
    if (!offer) return
    setBusy(true); setErr(null)
    if (!idemKey.current) idemKey.current = `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
    try {
      setLoan(await api.checkoutAccept(bill.cat, bill.amount, offer.n_instalments, ack, idemKey.current, offer.kfs_sha256))
      setKfsOpen(false)
      await loadPre()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(false) }
  }
  const reset = async () => {
    await api.checkoutReset(); setLoan(null); setSplit(3); idemKey.current = ''; await loadPre()
  }

  const balance = pre?.available_balance
  return (
    <div className="grid gap-6 lg:grid-cols-[420px_1fr]">
      {/* phone mock */}
      <div className="mx-auto w-full max-w-[400px] rounded-[2.4rem] border-[10px] border-slate-900 bg-white shadow-2xl">
        <div className="rounded-t-[1.7rem] bg-navy px-5 pb-5 pt-6 text-white">
          <div className="flex items-center justify-between text-xs text-white/70"><span>9:41</span><span className="flex items-center gap-1"><Lock className="h-3 w-3" /> Paytm Secure Checkout</span></div>
          <div className="mt-4 text-sm text-white/70">Paying</div>
          <div className="text-lg font-semibold">{bill.title}</div>
          <div className="num mt-1 text-3xl font-extrabold">{inr(bill.amount)}</div>
          <div className="mt-1 text-xs text-amber-300">{bill.sub}</div>
        </div>
        <div className="space-y-3 p-5">
          <div className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm">
            <span>Paytm UPI · HDFC ••4521</span>
            <span data-testid="balance" className={`num font-semibold ${balance !== undefined && balance < bill.amount ? 'text-bad' : 'text-ok'}`}>
              Bal {balance === undefined ? '…' : inr(balance)}
            </span>
          </div>

          {!consent?.active ? (
            <button onClick={grant} className="w-full rounded-xl border border-navy py-3 text-sm font-semibold text-navy">
              Allow PulseCredit to check my UPI inflows (DPDP consent)
            </button>
          ) : busy && !res ? (
            <div className="text-center text-xs text-slate-500">Checking your pre-approved line…</div>
          ) : null}

          {err && <ErrorBox error={err} />}

          {pre && pre.exposure.open_loans > 0 && !loan && res && res.decision !== 'NOT_NEEDED' && (
            <div data-testid="exposure-banner" className="rounded-lg bg-amber-50 px-3 py-2 text-[11px] text-amber-900 ring-1 ring-amber-200">
              Evaluated against {pre.exposure.open_loans} open loan{pre.exposure.open_loans > 1 ? 's' : ''} · EMI {inr(pre.exposure.existing_monthly_emi_inr, 0)}/mo ·
              line used {inr(pre.exposure.outstanding_principal_inr)}/{inr(pre.credit_line_inr)}. <b>Reset demo</b> to start fresh.
            </div>
          )}

          {loan ? (
            <div data-testid="sanctioned" className="rounded-2xl bg-emerald-50 p-5 text-center">
              <CheckCircle2 className="mx-auto h-10 w-10 text-ok" />
              <div className="mt-2 font-bold text-emerald-800">Payment successful · bill paid in full</div>
              <div className="mt-1 text-sm text-emerald-700">{loan.message}</div>
              <div className="mt-3 space-y-1 text-left text-xs text-emerald-900">
                <div>Loan id <b className="font-mono">{loan.loan_id}</b></div>
                <div>Cooling-off until <b>{loan.cooling_off_ends}</b>: cancel by repaying the principal, no fee</div>
                {loan.mandate && <div data-testid="mandate">UPI-Autopay mandate {loan.mandate.status} · max {inr(loan.mandate.max_debit_inr, 2)} per debit on {loan.mandate.debit_dates.join(', ')}</div>}
                <div>Next auto-debit {loan.schedule[1]?.due}: {inr(loan.schedule[1]?.amount ?? 0, 2)}</div>
              </div>
            </div>
          ) : res?.decision === 'NOT_NEEDED' ? (
            <div data-testid="not-needed" className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
              <CheckCircle2 className="mr-1 inline h-4 w-4" /> {res.message}
              <button className="mt-3 w-full rounded-xl bg-navy py-3 text-sm font-bold text-white">Pay {inr(bill.amount)} from balance</button>
            </div>
          ) : res && offer && !kfsOpen ? (
            <div data-testid="offer" className="rounded-2xl border-2 border-cyan bg-sky-50/60 p-4">
              <div className="text-xs font-semibold text-red-600">Short by {inr(res.shortfall_inr)}: this payment would fail</div>
              <div className="mt-1 flex items-center justify-between">
                <div className="font-bold text-navy">{offer.product} · pre-approved</div>
                <Badge tone="cyan">{offer.headline}</Badge>
              </div>
              <div className="mt-3 space-y-2">
                {offer.installments.map((i) => (
                  <div key={i.n} className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2"><span className="grid h-5 w-5 place-items-center rounded-full bg-navy text-[10px] font-bold text-white">{i.n}</span>{i.n === 1 ? 'Today, from your balance' : i.due}</span>
                    <span className="num font-semibold">{inr(i.amount, 2)}</span>
                  </div>
                ))}
              </div>
              <div className="mt-2 text-[11px] text-slate-500">
                {inr(offer.credit_amount_inr, 2)} credit paid to the biller by {offer.lender}. One-time processing fee {inr(offer.processing_fee_inr, 2)},
                no interest; the all-in APR of {offer.apr_pct}% includes the fee. Offer appeared in {res.latency_ms.toFixed(1)} ms.
              </div>
              <button onClick={() => setKfsOpen(true)} className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl bg-navy py-3 text-sm font-bold text-white">
                <FileText className="h-4 w-4" /> Review Key Facts & pay {inr(offer.upfront_today_inr, 2)} now
              </button>
            </div>
          ) : res && offer && kfsOpen ? (
            <div data-testid="kfs" className="rounded-2xl border border-slate-300 p-3 text-xs">
              <div className="mb-2 font-bold text-navy">Key Fact Statement (summary)</div>
              <dl className="space-y-1">
                {Object.entries(offer.kfs_summary).map(([k, v]) => (
                  <div key={k} className="grid grid-cols-[110px_1fr] gap-2">
                    <dt className="text-slate-500">{KFS_LABELS[k] ?? k}</dt><dd className="font-medium text-slate-800">{fmtKfs(k, v)}</dd>
                  </div>
                ))}
              </dl>
              <label className="mt-3 flex items-start gap-2">
                <input data-testid="kfs-ack" type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5" />
                <span>I have read the Key Fact Statement and understand the 3-day cooling-off period.</span>
              </label>
              <div className="mt-3 flex gap-2">
                <button onClick={() => setKfsOpen(false)} className="flex-1 rounded-xl border border-slate-300 py-2 font-semibold">Back</button>
                <button data-testid="confirm-pay" onClick={accept} disabled={!ack || busy}
                  className="flex-[2] rounded-xl bg-navy py-2 font-bold text-white disabled:opacity-40">
                  {busy ? 'Sanctioning…' : `Confirm & pay ${inr(offer.upfront_today_inr, 2)}`}
                </button>
              </div>
            </div>
          ) : res?.decision === 'DECLINED' ? (
            <div data-testid="declined" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">
              <div className="font-semibold"><XCircle className="mr-1 inline h-4 w-4" /> Not approved for {inr(res.shortfall_inr)} right now</div>
              {res.exposure.open_loans > 0 && 'affordability_ratio' in res.signals && (
                <div data-testid="responsible" className="mt-1 text-xs font-medium">
                  Responsible lending: declining protects Arjun. With his open loan, EMIs would reach {(res.signals.affordability_ratio * 100).toFixed(0)}% of disposable income (limit 40%).
                </div>
              )}
              <ul className="mt-1 list-disc pl-5 text-xs">{res.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
              {res.counter_offer && (
                <div className="mt-3 rounded-lg bg-white p-3 text-xs text-slate-700">
                  <div className="font-semibold text-navy">Counter-offer</div>
                  <div>{res.counter_offer.message}</div>
                  {res.counter_offer.type === 'LONGER_SPLIT' && res.counter_offer.offer && (
                    <button data-testid="counter" onClick={() => setSplit(res.counter_offer!.n_instalments)}
                      className="mt-2 w-full rounded-lg bg-cyan py-2 font-bold text-navy">
                      Use Pay in {res.counter_offer.n_instalments} · {res.counter_offer.offer.headline}
                    </button>
                  )}
                </div>
              )}
              {!res.counter_offer && <div className="mt-2 text-xs">No alternative offer today. Your line is re-reviewed after the next salary credit.</div>}
            </div>
          ) : null}
        </div>
      </div>

      {/* engine side */}
      <div className="space-y-5">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Credit at the moment of need · no loan application</div>
          <h1 className="text-2xl font-bold text-navy">Arjun Mehta · Salaried UPI user · Bengaluru</h1>
          <p data-testid="moment" className="text-sm text-slate-600">
            <b>Who:</b> {pre?.segment ?? 'Salaried UPI user'} · <b>Moment:</b> {res && res.shortfall_inr > 0 ? `shortfall of ${inr(res.shortfall_inr)} detected at checkout` : 'checkout'} ·{' '}
            <b>Pre-approved line:</b> {pre ? `${inr(pre.line_available_inr)} free of ${inr(pre.credit_line_inr)}` : '…'}
            {pre && <span className="text-slate-400"> (fetched in {pre.latency_ms.toFixed(1)} ms)</span>}
          </p>
          <p className="text-xs text-slate-500">Underwritten in real time from 90 days of UPI salary credits and bill payments (due date vs paid date). No bureau pull, no forms; credit only covers the shortfall.</p>
        </div>
        <div className="text-xs text-slate-500">Demo order: <b>1</b> pay with credit → <b>2</b> the next bill is judged against that open loan → <b>3</b> affordability (FOIR) and the line cap → <b>4</b> no shortfall, no credit.</div>
        <div className="grid gap-3 md:grid-cols-4">
          {BILLS.map((b, i) => (
            <button key={b.title} onClick={() => pick(i)} data-testid={`bill-${i}`}
              className={`card flex items-center gap-3 p-4 text-left transition ${sel === i ? 'ring-2 ring-cyan' : 'hover:ring-1 hover:ring-slate-300'}`}>
              <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-navy text-xs font-bold text-white">{i + 1}</span>
              <b.icon className="h-5 w-5 shrink-0 text-navy" />
              <div>
                <div className="text-sm font-semibold text-navy">{b.tile}</div>
                <div className="num text-lg font-bold">{inr(b.amount)}</div>
                <div className="text-[10px] text-slate-500">{b.hint}</div>
              </div>
            </button>
          ))}
        </div>

        {pre && (
          <Card title="Exposure on the pre-approved line" icon={<ShieldCheck className="h-4 w-4 text-cyan" />}
            right={<button onClick={reset} data-testid="reset" className="flex items-center gap-1 text-xs text-slate-500 hover:text-navy"><RotateCcw className="h-3.5 w-3.5" /> Reset demo</button>}>
            <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
              <Stat k="Line" v={inr(pre.credit_line_inr)} s="50% of salary, cap ₹50k" />
              <Stat k="Used" v={inr(pre.exposure.outstanding_principal_inr)} s={`${pre.exposure.open_loans} open loan(s)`} />
              <Stat k="Existing EMIs" v={inr(pre.exposure.existing_monthly_emi_inr)} s="per month" />
              <Stat k="Next salary" v={pre.next_salary_date} s={`avg ${inr(pre.avg_monthly_salary)}`} />
            </div>
            {pre.open_loans.length > 0 && (
              <ul className="mt-3 space-y-1 text-xs text-slate-600">
                {pre.open_loans.map((l) => <li key={l.loan_id} className="font-mono">{l.loan_id} · {l.merchant_category} · {inr(l.principal_inr, 2)} · EMI {inr(l.monthly_emi_inr, 2)} · cooling-off to {l.cooling_off_ends}</li>)}
              </ul>
            )}
          </Card>
        )}

        {res && res.decision !== 'NOT_NEEDED' ? (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="card p-4">
                <div className="flex items-center gap-1 text-[11px] font-semibold uppercase text-slate-500"><Timer className="h-3.5 w-3.5" /> Server latency</div>
                <div data-testid="latency" className={`num text-2xl font-extrabold ${res.latency_ms < 150 ? 'text-ok' : 'text-bad'}`}>{res.latency_ms.toFixed(2)} ms</div>
                <div className="text-[11px] text-slate-400">Profile rebuilt per call · round trip {rtt} ms · SLA &lt;150 ms</div>
              </div>
              {'avg_monthly_salary' in res.signals && <>
                <Stat k="Monthly salary" v={inr(res.signals.avg_monthly_salary)} s={`${res.signals.salary_credits_90d}/3 credits, day ${res.signals.salary_day}`} />
                <Stat k="Disposable / month" v={inr(res.signals.monthly_disposable)} s={`existing EMIs ${inr(res.signals.existing_monthly_emi)}`} />
                <Stat k="EMI-to-disposable" v={`${(res.signals.affordability_ratio * 100).toFixed(1)}%`} s="all EMIs, limit 40%" />
              </>}
            </div>
            <Card title="Real-time decision checks" icon={<ShieldCheck className="h-4 w-4 text-cyan" />}
              right={<Badge tone={res.approved ? 'ok' : 'bad'}>{res.decision} · {res.category_priority}</Badge>}>
              <ul className="space-y-2">
                {res.checks.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-3 rounded-lg bg-canvas px-3 py-2 text-sm">
                    <span className="flex items-center gap-2">
                      {c.pass ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <XCircle className="h-4 w-4 text-bad" />}{c.check}
                    </span>
                    <span className="num font-mono text-xs text-slate-500">{c.value} / {c.threshold}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </>
        ) : null}
      </div>
    </div>
  )
}

const Stat = ({ k, v, s }: { k: string; v: string; s: string }) => (
  <div className="card p-4">
    <div className="text-[11px] font-semibold uppercase text-slate-500">{k}</div>
    <div className="num text-xl font-bold text-navy">{v}</div>
    <div className="text-[11px] text-slate-400">{s}</div>
  </div>
)
