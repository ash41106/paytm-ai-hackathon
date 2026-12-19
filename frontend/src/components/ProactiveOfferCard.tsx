import { useEffect, useState } from 'react'
import { TrendingDown } from 'lucide-react'
import { api, ApiError, inr } from '../api/client'
import { Badge } from './ui'
import type { Forecast, LenderId, MerchantId, ProactiveOffer } from '../api/types'

/** Right-sized, right-timed offer: expected-gap default, slow-sales upper option, free early-repay bridge,
 *  the opening-cash assumption with a "my balance" override that recomputes the crunch. */
export default function ProactiveOfferCard({ merchantId, initial, forecast, onView }: {
  merchantId: MerchantId; initial: ProactiveOffer; forecast: Forecast
  onView: (amount: number, lenderId: LenderId, flexPct: number | null) => void
}) {
  const [po, setPo] = useState(initial)
  const [fc, setFc] = useState(forecast)
  const [bal, setBal] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [upper, setUpper] = useState(false)
  useEffect(() => { setPo(initial); setFc(forecast); setBal(''); setUpper(initial.offer?.default_option === 'slow_only') }, [initial, forecast])
  useEffect(() => { if (po.offer?.default_option === 'slow_only') setUpper(true) }, [po])
  const recompute = () => {
    const v = Number(bal)
    if (!Number.isFinite(v) || v < 0) { setErr('Enter a balance of ₹0 or more'); return }
    api.merchantForecast(merchantId, v).then((r) => { setPo(r.proactive_offer); setFc(r.forecast); setErr(null) })
      .catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }
  const o = po.offer
  const cm = fc.cash_model
  return (
    <div data-testid="proactive-offer" className="card border-warn/40 bg-amber-50/70 p-4">
      <div className="flex items-start gap-3">
        <TrendingDown className="mt-0.5 h-5 w-5 text-warn" />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-amber-900">Cash-flow heads-up</div>
          <div className="text-sm text-amber-800">{fc.message}</div>
          {cm && (
            <div data-testid="opening-cash" className="mt-1 text-[11px] text-slate-600">
              {cm.opening_cash_source === 'merchant_entered'
                ? <>Using your balance of {inr(cm.opening_cash_inr)}.</>
                : <>Assumes {inr(cm.opening_cash_inr)} cash today (your last 7 days of net UPI inflow; we cannot see your bank balance).</>}
              <span className="ml-1 inline-flex items-center gap-1">
                <input value={bal} onChange={(e) => setBal(e.target.value.replace(/[^0-9]/g, ''))} placeholder="My bank balance ₹"
                  aria-label="Your bank balance" className="w-32 rounded border border-slate-200 px-1.5 py-0.5" />
                <button onClick={recompute} disabled={!bal} className="rounded bg-navy px-2 py-0.5 font-semibold text-white disabled:opacity-40">Recalculate</button>
              </span>
              {err && <div className="text-bad">{err}</div>}
            </div>
          )}
          {po.show_offer && o ? (
            <>
              {o.default_option === 'slow_only' && <Badge tone="cyan">Standby bridge</Badge>}
              <div className="mt-2 text-sm font-semibold text-navy">{o.headline}</div>
              <div className="mt-1 flex gap-1 text-xs">
                {o.amount_inr > 0 && <button onClick={() => setUpper(false)} className={`rounded-full px-2 py-0.5 ${!upper ? 'bg-navy text-white' : 'bg-white text-slate-600'}`}>Expected need {inr(o.amount_inr)}</button>}
                {o.upper_amount_inr > o.amount_inr && (
                  <button onClick={() => setUpper(true)} className={`rounded-full px-2 py-0.5 ${upper ? 'bg-navy text-white' : 'bg-white text-slate-600'}`}>If sales stay slow {inr(o.upper_amount_inr)}</button>
                )}
              </div>
              <dl data-testid="bridge" className="mt-1 grid grid-cols-2 gap-x-3 text-[11px] text-slate-700">
                <dt>Lender</dt><dd>{o.lender_name}</dd>
                <dt>Processing fee</dt><dd>₹0 (waived by lender, simulated)</dd>
                {o.expected_repaid_in_window_inr !== null && <><dt>Repaid from sales in window</dt><dd>~{inr(o.expected_repaid_in_window_inr)}</dd></>}
                {o.rolls_into_flex_inr !== null && <><dt>Continues on Flex if not prepaid</dt><dd>~{inr(o.rolls_into_flex_inr)} · ~{o.expected_total_days_if_not_prepaid} days in total</dd></>}
                <dt>All-in APR</dt><dd>{o.all_in_apr_pct}% (no fee, simple interest)</dd>
                <dt>Bridge window</dt><dd>{o.tenure_days} days, repay by {o.repay_by}</dd>
                <dt>Interest if held to the end</dt><dd>{inr(upper ? o.upper_interest_if_held_to_end_inr : o.interest_if_held_to_end_inr, 2)}</dd>
              </dl>
              <div className="mt-0.5 text-[11px] text-emerald-800">{o.repayment}</div>
              <div className="text-[11px] text-slate-500">{o.fee_note}</div>
              <button onClick={() => onView(upper ? o.upper_amount_inr : o.amount_inr, o.lender_id, null)}
                className="mt-2 rounded-lg bg-navy px-3 py-1.5 text-xs font-semibold text-white">
                View Bridge KFS for {inr(upper ? o.upper_amount_inr : o.amount_inr)}
              </button>
              {po.delivery && (
                <div className="mt-2 text-[11px] text-slate-500">
                  Nudge: {po.delivery.channels.join(' + ') || 'muted (frequency cap)'} at {po.delivery.scheduled_at.replace('T', ' ').slice(0, 16)} IST
                  · quiet hours {po.delivery.quiet_hours_ist} · {po.delivery.frequency_cap}
                  {po.delivery.soundbox_voice_hi && <div className="mt-0.5 italic">Soundbox: “{po.delivery.soundbox_voice_hi}”</div>}
                </div>
              )}
            </>
          ) : (
            <div className="mt-2 text-xs text-slate-600">No offer: {po.suppressed_reasons.join(', ').replace(/_/g, ' ').toLowerCase()}.</div>
          )}
        </div>
      </div>
    </div>
  )
}
