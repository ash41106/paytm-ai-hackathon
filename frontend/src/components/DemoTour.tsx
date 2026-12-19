import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, PlayCircle, X } from 'lucide-react'
import type { MerchantId, Role } from '../api/types'

export type TourTab = 'merchant' | 'risk' | 'checkout' | 'profit'
export interface TourStep { title: string; merchant?: MerchantId; role: Role; tab: TourTab; focus?: string; say: string }

/** The 3-minute judge walk-through: each step switches persona, role and tab, scrolls to the evidence and narrates it. */
export const STEPS: TourStep[] = [
  { title: 'Credit at the right moment', merchant: 'electronics_priya', role: 'MERCHANT', tab: 'merchant', focus: '[data-testid=proactive-offer]',
    say: 'Priya’s committed supplier payment beats her off-season sales in 4 days: a ₹36,000 no-fee Bridge, honest about how much is repaid in the window.' },
  { title: 'Pay as you earn, not a bouncing EDI', merchant: 'electronics_priya', role: 'MERCHANT', tab: 'merchant', focus: '[data-testid=cost-compare]',
    say: 'Fixed EDI would have bounced 7 times in 30 days; Flex bounces 0 with a lower daily average, with every Trust Charter promise proven on her own data.' },
  { title: 'A ladder merchants can see', merchant: 'kirana_ramesh', role: 'MERCHANT', tab: 'merchant', focus: '[data-testid=ladder-what-if]',
    say: 'Ramesh sees his rung, the exact criteria for the next one and a what-if: slide sales up and watch the next rung unlock. Low sales pause, never punish.' },
  { title: 'Fraud blocked, grey cases reviewed', merchant: 'fraud_vikram', role: 'RISK_OFFICER', tab: 'risk', focus: '[data-testid=fraud-reasons]',
    say: 'Vikram round-trips money through 4 time-ordered loops: 82/100 BLOCK with a loop proof. Grey cases go to a review queue with an SLA and maker-checker.' },
  { title: 'Moment-of-need checkout', role: 'MERCHANT', tab: 'checkout',
    say: 'Arjun is ₹7,200 short on a ₹12,000 bill: ₹8,000 is financed (the shortfall plus a small ₹800 reserve), all-in APR 20.27% (XIRR), hash-bound KFS and a UPI-Autopay mandate.' },
  { title: 'Honest economics for Paytm', role: 'MERCHANT', tab: 'profit', focus: '[data-testid=views]',
    say: 'Base case ₹167 net per loan (≈ ₹5 Cr a year); a CFO plan is about break-even. The levers to profit are shown, not hidden.' },
]

export default function DemoTour({ onApply, onClose }: { onApply: (s: TourStep) => void; onClose: () => void }) {
  const [i, setI] = useState(0)
  const s = STEPS[i]
  useEffect(() => {
    onApply(s)
    if (s.focus) {
      const t = window.setTimeout(() => document.querySelector(s.focus!)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 2200)
      return () => window.clearTimeout(t)
    }
  }, [i])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div data-testid="demo-tour" className="fixed bottom-4 left-1/2 z-50 w-[min(760px,94vw)] -translate-x-1/2 rounded-2xl bg-navy p-4 text-white shadow-2xl ring-1 ring-cyan/40">
      <div className="flex items-center justify-between text-xs text-white/60">
        <span className="flex items-center gap-1"><PlayCircle className="h-4 w-4 text-cyan" /> Demo tour · step {i + 1} of {STEPS.length}</span>
        <button onClick={onClose} aria-label="Close tour" className="rounded p-1 hover:bg-white/10"><X className="h-4 w-4" /></button>
      </div>
      <div data-testid="tour-title" className="mt-1 text-base font-bold">{s.title}</div>
      <div data-testid="tour-say" className="mt-1 text-sm text-white/85">{s.say}</div>
      <div className="mt-3 flex items-center justify-between">
        <div className="flex gap-1">{STEPS.map((_, k) => <span key={k} className={`h-1.5 w-6 rounded ${k <= i ? 'bg-cyan' : 'bg-white/20'}`} />)}</div>
        <div className="flex gap-2">
          <button disabled={i === 0} onClick={() => setI(i - 1)} className="flex items-center gap-1 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-semibold disabled:opacity-30"><ChevronLeft className="h-4 w-4" /> Back</button>
          {i < STEPS.length - 1
            ? <button data-testid="tour-next" onClick={() => setI(i + 1)} className="flex items-center gap-1 rounded-lg bg-cyan px-3 py-1.5 text-xs font-semibold text-navy">Next <ChevronRight className="h-4 w-4" /></button>
            : <button onClick={onClose} className="rounded-lg bg-cyan px-3 py-1.5 text-xs font-semibold text-navy">Finish</button>}
        </div>
      </div>
    </div>
  )
}
