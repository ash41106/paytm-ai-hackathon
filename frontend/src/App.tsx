import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity, BadgeIndianRupee, ChevronDown, Lock, ShieldCheck, ShieldOff, ShoppingCart, Store, UserCog,
} from 'lucide-react'
import { api, ApiError, setPrincipal, setRole as setApiRole, STAFF } from './api/client'
import DemoTour, { type TourStep } from './components/DemoTour'
import type { Analysis, ConsentStatus, MerchantId, Role } from './api/types'
import MerchantView from './components/MerchantView'
import RiskUnderwriterView from './components/RiskUnderwriterView'
import CheckoutCreditView from './components/CheckoutCreditView'
import PaytmProfitView from './components/PaytmProfitView'
import { ErrorBox, Spinner } from './components/ui'

const MERCHANTS: { id: MerchantId; label: string; sub: string }[] = [
  { id: 'kirana_ramesh', label: 'Ramesh', sub: 'Healthy Kirana · Gurugram' },
  { id: 'electronics_priya', label: 'Priya', sub: 'Seasonal Electronics · Jaipur' },
  { id: 'fraud_vikram', label: 'Vikram', sub: 'VM Traders · Noida' },
]

const TABS = [
  { id: 'merchant', label: 'Merchant App', icon: Store },
  { id: 'risk', label: 'Risk & NBFC Underwriter', icon: Activity },
  { id: 'checkout', label: 'Checkout Credit', icon: ShoppingCart },
  { id: 'profit', label: 'Paytm Profit', icon: BadgeIndianRupee },
] as const
type TabId = (typeof TABS)[number]['id']

export default function App() {
  const [merchant, setMerchant] = useState<MerchantId>('kirana_ramesh')
  const [role, setRole] = useState<Role>('MERCHANT')
  const [tab, setTab] = useState<TabId>('merchant')
  const [tour, setTour] = useState(false)
  const [consent, setConsent] = useState<ConsentStatus | null>(null)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [auditTick, setAuditTick] = useState(0)
  const reqId = useRef(0) // only the latest persona/role request may write state

  const changeRole = (r: Role) => { setApiRole(r); setRole(r) }

  const load = useCallback(async (id: MerchantId) => {
    const my = ++reqId.current
    setPrincipal(id)  // demo login as this merchant (one click)
    const stale = () => my !== reqId.current
    setLoading(true)
    setError(null)
    setAnalysis(null) // never render one persona's data under another persona's id
    try {
      const c = await api.consent(id)
      if (stale()) return
      setConsent(c)
      if (!c.active) return
      const res = await api.analyze(id)
      if (stale()) return
      setAnalysis(res)
      setAuditTick((t) => t + 1)
    } catch (e) {
      if (stale()) return
      setAnalysis(null)
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      if (!stale()) setLoading(false)
    }
  }, [])

  // reload on persona or role change (the role changes PII masking in the response)
  useEffect(() => { void load(merchant) }, [merchant, role, load])

  const toggleConsent = async () => {
    const action = consent?.active ? 'revoke' : 'grant'
    const c = await api.toggleConsent(merchant, action)
    setConsent(c)
    setAuditTick((t) => t + 1)
    if (action === 'grant') await load(merchant)
    else setAnalysis(null)
  }

  const needsMerchantData = tab === 'merchant' || tab === 'risk'
  // The Checkout tab is about the consumer (Arjun): the header shows HIS consent, not the merchant's.
  const [arjunConsent, setArjunConsent] = useState<ConsentStatus | null>(null)
  useEffect(() => { if (tab === 'checkout') api.consent('consumer_arjun').then(setArjunConsent).catch(() => undefined) }, [tab])
  const toggleArjun = async () => {
    setArjunConsent(await api.toggleConsent('consumer_arjun', arjunConsent?.active ? 'revoke' : 'grant'))
    setAuditTick((t) => t + 1)
  }
  const pill = tab === 'checkout' ? arjunConsent : consent

  return (
    <div className="min-h-screen">
      <header className="sticky top-[36px] z-30 bg-navy text-white shadow-lg">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-6 gap-y-3 px-6 py-3">
          <div className="flex items-center gap-2.5">
            <div className="grid h-9 w-9 place-items-center rounded-xl bg-white/10 ring-1 ring-white/20">
              <svg viewBox="0 0 32 32" className="h-6 w-6"><path d="M4 17h6l3-8 5 14 3-6h7" stroke="#00BAF2" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </div>
            <div className="leading-tight">
              <div className="text-[17px] font-bold tracking-tight">
                <span className="text-cyan">Paytm</span> PulseCredit
              </div>
              <div className="text-[11px] text-white/60">AI LSP Engine · RBI DLD 2025 · DPDP 2023</div>
            </div>
          </div>

          {needsMerchantData && (
          <label data-testid="merchant-persona" className="relative ml-auto flex items-center">
            <span className="mr-2 text-xs text-white/60">Merchant persona</span>
            <select
              value={merchant}
              onChange={(e) => setMerchant(e.target.value as MerchantId)}
              className="appearance-none rounded-lg bg-white/10 py-1.5 pl-3 pr-8 text-sm font-medium ring-1 ring-white/20 outline-none focus:ring-cyan"
            >
              {MERCHANTS.map((m) => (
                <option key={m.id} value={m.id} className="text-slate-900">{m.label}: {m.sub}</option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-2 h-4 w-4 text-white/70" />
          </label>

          )}
          {tab === 'checkout' && (
            <div data-testid="consumer-persona" className="ml-auto text-sm"><span className="mr-2 text-xs text-white/60">Consumer</span><b>Arjun Mehta</b> · Salaried · Bengaluru</div>
          )}
          {tab === 'profit' && <div className="ml-auto text-xs text-white/60">Portfolio view · no personal data</div>}

          {tab !== 'profit' && (
          <button
            onClick={tab === 'checkout' ? toggleArjun : toggleConsent}
            title={pill?.active ? 'Click to revoke consent: underwriting will be blocked live' : 'Click to grant purpose-bound consent'}
            className={`flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition ${
              pill?.active ? 'bg-ok/15 text-emerald-200 ring-ok/40 hover:bg-ok/25' : 'bg-bad/20 text-red-200 ring-bad/40 hover:bg-bad/30'}`}
          >
            {pill?.active ? <ShieldCheck className="h-4 w-4" /> : <ShieldOff className="h-4 w-4" />}
            {tab === 'checkout' && <span className="opacity-80">Arjun ·</span>}
            {pill?.active
              ? <>Consent Active · Hash {pill.consent_hash?.slice(0, 8)}… <span className="opacity-70 underline">Revoke</span></>
              : <>Consent {pill?.status === 'REVOKED' ? 'Revoked' : 'Missing'} · <span className="underline">Grant</span></>}
          </button>
          )}

          {tab !== 'checkout' && (
          <div className="flex items-center rounded-lg bg-white/10 p-0.5 text-xs ring-1 ring-white/20"
            title="Demo login: a signed, 30-minute token is issued for the selected person; the server ignores role headers">
            <UserCog className="mx-1.5 h-4 w-4 text-white/60" />
            <span data-testid="signed-in-as" className="mr-1 text-[10px] text-white/60">Signed in: {role === 'RISK_OFFICER' ? STAFF : merchant}</span>
            {(['MERCHANT', 'RISK_OFFICER'] as Role[]).map((r) => (
              <button key={r} onClick={() => changeRole(r)}
                className={`rounded-md px-2.5 py-1 font-semibold ${role === r ? 'bg-cyan text-navy' : 'text-white/70 hover:text-white'}`}>
                {r === 'MERCHANT' ? 'Merchant' : 'Risk Officer'}
              </button>
            ))}
          </div>
          )}
        </div>
        <nav className="mx-auto flex max-w-[1400px] gap-1 px-6">
          <button data-testid="start-tour" onClick={() => setTour(true)}
            className="order-last ml-auto my-1.5 rounded-lg bg-cyan px-3 py-1 text-xs font-bold text-navy">▶ Demo tour</button>
          {TABS.map(({ id, label, icon: Icon }) => (
            <button key={id} onClick={() => setTab(id)}
              className={`flex items-center gap-2 rounded-t-lg px-4 py-2.5 text-sm font-semibold transition ${
                tab === id ? 'bg-canvas text-navy' : 'text-white/70 hover:bg-white/5 hover:text-white'}`}>
              <Icon className="h-4 w-4" /> {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-[1400px] px-6 py-6">
        {needsMerchantData && consent && !consent.active && (
          <ConsentGate merchantLabel={MERCHANTS.find((m) => m.id === merchant)!.label} consent={consent} onGrant={toggleConsent} />
        )}
        {needsMerchantData && consent?.active && loading && !analysis && <Spinner />}
        {needsMerchantData && error && <ErrorBox error={error} />}

        {tab === 'merchant' && consent?.active && analysis && (
          <MerchantView analysis={analysis} merchantId={merchant} onAccepted={() => { setAuditTick((t) => t + 1); void load(merchant); }} />
        )}
        {tab === 'risk' && consent?.active && analysis && (
          <RiskUnderwriterView analysis={analysis} merchantId={merchant} role={role} auditTick={auditTick}
            onSwitchRole={() => changeRole('RISK_OFFICER')} />
        )}
        {tab === 'checkout' && <CheckoutCreditView consent={arjunConsent} onConsent={setArjunConsent} />}
        {tab === 'profit' && <PaytmProfitView />}
      </main>

      <footer className="mx-auto max-w-[1400px] px-6 pb-8 text-center text-xs text-slate-400">
        Paytm acts only as a Lending Service Provider. All loans are originated by RBI-regulated NBFC partners (simulated). Every number on this page is computed live by the FastAPI engine.
      </footer>
      {tour && <DemoTour onClose={() => setTour(false)} onApply={(st: TourStep) => {
        if (st.merchant) setMerchant(st.merchant)
        changeRole(st.role)
        setTab(st.tab as TabId)
      }} />}
    </div>
  )
}

function ConsentGate({ merchantLabel, consent, onGrant }: { merchantLabel: string; consent: ConsentStatus; onGrant: () => void }) {
  return (
    <div className="card mx-auto max-w-2xl p-8 text-center">
      <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-navy/5">
        <Lock className="h-7 w-7 text-navy" />
      </div>
      <h2 className="mt-4 text-xl font-bold text-navy">DPDP Act 2023: purpose-bound consent required</h2>
      <p className="mt-2 text-sm text-slate-600">
        The backend <b>rejects every underwriting call</b> for {merchantLabel} until consent is recorded in the SQLite consent ledger
        {consent.status === 'REVOKED' && <> (consent was <b className="text-bad">revoked</b>, so enforcement is active)</>}.
      </p>
      <div className="mx-auto mt-5 max-w-md rounded-xl bg-canvas p-4 text-left text-sm">
        <div className="text-xs font-semibold uppercase text-slate-500">Purpose ({consent.purpose_code})</div>
        <div className="mt-1 font-medium text-navy">“{consent.purpose}”</div>
        <ul className="mt-3 space-y-1 text-xs text-slate-600">
          <li>• Data scope: 90-day Soundbox settlements and UPI inflows/outflows only</li>
          <li>• Validity: 180 days · revocable at any time from the top bar</li>
          <li>• Recorded as a SHA-256 hashed payload with a timestamp, purpose code and expiry</li>
        </ul>
      </div>
      <button onClick={onGrant} className="mt-6 rounded-xl bg-navy px-6 py-3 text-sm font-semibold text-white shadow hover:bg-navy-2">
        I consent: analyze my cash flows
      </button>
    </div>
  )
}
