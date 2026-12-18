import { useEffect, useState } from 'react'
import { CheckCircle2, Hospital, Lock, Plane, ShieldCheck, Timer, XCircle, Zap } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import type { CheckoutCategory, CheckoutResult, ConsentStatus } from '../api/types'
import { Badge, Card, ErrorBox } from './ui'

const BILLS: { cat: CheckoutCategory; amount: number; title: string; sub: string; icon: typeof Zap }[] = [
  { cat: 'Electricity Bill', amount: 12000, title: 'BESCOM Electricity', sub: 'Urgent: disconnection notice, due today', icon: Zap },
  { cat: 'Flight Booking', amount: 15500, title: 'BLR → DEL · IndiGo 6E-2134', sub: 'Family emergency travel, departs tonight', icon: Plane },
  { cat: 'Hospital', amount: 20000, title: 'Manipal Hospital Deposit', sub: 'Emergency admission advance', icon: Hospital },
]

export default function CheckoutCreditView() {
  const [sel, setSel] = useState(0)
  const [consent, setConsent] = useState<ConsentStatus | null>(null)
  const [res, setRes] = useState<CheckoutResult | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [paid, setPaid] = useState(false)
  const [rtt, setRtt] = useState<number | null>(null)
  const bill = BILLS[sel]

  useEffect(() => { api.consent('consumer_arjun').then(setConsent).catch(() => undefined) }, [])
  useEffect(() => { setRes(null); setPaid(false); setErr(null) }, [sel])

  const grant = async () => setConsent(await api.toggleConsent('consumer_arjun', 'grant'))
  const evaluate = async () => {
    setBusy(true); setErr(null); setPaid(false)
    const t = performance.now()
    try {
      setRes(await api.checkout(bill.cat, bill.amount))
      setRtt(Math.round(performance.now() - t))
    } catch (e) {
      setRes(null)
      setErr(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(false) }
  }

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
            <span className="num font-semibold text-bad">Bal {inr(4800)}</span>
          </div>
          <div className="text-xs text-red-600">Short by {inr(bill.amount - 4800)}: the payment would fail</div>

          {!consent?.active ? (
            <button onClick={grant} className="w-full rounded-xl border border-navy py-3 text-sm font-semibold text-navy">
              Allow PulseCredit to check my UPI inflows (DPDP consent)
            </button>
          ) : (
            <button onClick={evaluate} disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-xl bg-cyan py-3 text-sm font-bold text-navy shadow hover:brightness-105 disabled:opacity-60">
              <Zap className="h-4 w-4" /> {busy ? 'Evaluating…' : 'Evaluate instant credit'}
            </button>
          )}

          {err && <ErrorBox error={err} />}

          {res?.approved && res.offer && !paid && (
            <div className="rounded-2xl border-2 border-cyan bg-sky-50/60 p-4">
              <div className="flex items-center justify-between">
                <div className="font-bold text-navy">{res.offer.product}</div>
                <Badge tone="ok">0% interest</Badge>
              </div>
              <div className="mt-3 space-y-2">
                {res.offer.installments.map((i) => (
                  <div key={i.n} className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2"><span className="grid h-5 w-5 place-items-center rounded-full bg-navy text-[10px] font-bold text-white">{i.n}</span>{i.note}</span>
                    <span className="num font-semibold">{inr(i.amount, 2)}</span>
                  </div>
                ))}
              </div>
              <div className="mt-2 text-[11px] text-slate-500">
                Convenience fee {inr(res.offer.convenience_fee_inr, 2)} · APR {res.offer.apr_pct}% · {res.offer.lender} · 3-day cooling-off · zero paperwork
              </div>
              <button onClick={() => setPaid(true)} className="mt-3 w-full rounded-xl bg-navy py-3 text-sm font-bold text-white">
                Pay {inr(res.offer.installments[0].amount, 2)} now · 1-tap
              </button>
            </div>
          )}
          {res && !res.approved && (
            <div className="rounded-xl bg-red-50 p-3 text-sm text-red-700"><XCircle className="mr-1 inline h-4 w-4" /> Not eligible for instant credit right now.</div>
          )}
          {paid && res?.offer && (
            <div className="rounded-2xl bg-emerald-50 p-5 text-center">
              <CheckCircle2 className="mx-auto h-10 w-10 text-ok" />
              <div className="mt-2 font-bold text-emerald-800">Payment successful</div>
              <div className="text-sm text-emerald-700">{bill.title} paid in full. Next instalment due {res.offer.installments[1].due}.</div>
            </div>
          )}
        </div>
      </div>

      {/* engine side */}
      <div className="space-y-5">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan">Moment-of-need consumer credit</div>
          <h1 className="text-2xl font-bold text-navy">Arjun Mehta · Salaried · Bengaluru</h1>
          <p className="text-sm text-slate-500">Underwritten in real time from 90 days of UPI salary credits and bill payments. No bureau pull and no forms.</p>
        </div>
        <div className="grid gap-3 md:grid-cols-3">
          {BILLS.map((b, i) => (
            <button key={b.cat} onClick={() => setSel(i)}
              className={`card flex items-center gap-3 p-4 text-left transition ${sel === i ? 'ring-2 ring-cyan' : 'hover:ring-1 hover:ring-slate-300'}`}>
              <b.icon className="h-6 w-6 text-navy" />
              <div>
                <div className="text-sm font-semibold text-navy">{b.cat}</div>
                <div className="num text-lg font-bold">{inr(b.amount)}</div>
              </div>
            </button>
          ))}
        </div>

        {res ? (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="card p-4">
                <div className="flex items-center gap-1 text-[11px] font-semibold uppercase text-slate-500"><Timer className="h-3.5 w-3.5" /> Server latency</div>
                <div className={`num text-2xl font-extrabold ${res.latency_ms < 150 ? 'text-ok' : 'text-bad'}`}>{res.latency_ms.toFixed(2)} ms</div>
                <div className="text-[11px] text-slate-400">Round trip {rtt} ms · SLA &lt;150 ms</div>
              </div>
              <Stat k="Monthly salary" v={inr(res.signals.avg_monthly_salary)} s={`${res.signals.salary_credits_90d}/3 credits on time`} />
              <Stat k="Disposable / month" v={inr(res.signals.monthly_disposable)} s={`Spend ${inr(res.signals.avg_monthly_spend)}`} />
              <Stat k="Affordability ratio" v={`${(res.signals.affordability_ratio * 100).toFixed(1)}%`} s="instalment ÷ disposable" />
            </div>
            <Card title="Real-time decision checks" icon={<ShieldCheck className="h-4 w-4 text-cyan" />}
              right={<Badge tone={res.approved ? 'ok' : 'bad'}>{res.decision} · {res.category_priority}</Badge>}>
              <ul className="space-y-2">
                {res.checks.map((c) => (
                  <li key={c.check} className="flex items-center justify-between gap-3 rounded-lg bg-canvas px-3 py-2 text-sm">
                    <span className="flex items-center gap-2">
                      {c.pass ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <XCircle className="h-4 w-4 text-bad" />}{c.check}
                    </span>
                    <span className="num font-mono text-xs text-slate-500">{c.value}</span>
                  </li>
                ))}
              </ul>
              {res.offer && (
                <div className="mt-4 grid grid-cols-2 gap-2 text-xs md:grid-cols-3">
                  {Object.entries(res.offer.kfs_summary).map(([k, v]) => (
                    <div key={k} className="rounded-lg border border-slate-100 px-3 py-2">
                      <div className="text-[10px] uppercase text-slate-400">{k.replaceAll('_', ' ')}</div>
                      <div className="font-medium text-slate-700">{String(v)}</div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </>
        ) : (
          <div className="card grid place-items-center p-10 text-center text-sm text-slate-500">
            {consent?.active ? 'Press “Evaluate instant credit” in the checkout to run the live engine.' : 'Grant DPDP consent in the checkout to enable evaluation.'}
          </div>
        )}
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
