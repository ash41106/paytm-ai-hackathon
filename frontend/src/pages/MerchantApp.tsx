import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import {
  AlertTriangle, ArrowRight, BadgeCheck, CalendarHeart, CheckCircle2, ChevronRight, Circle, Download, Home, Languages,
  Loader2, LogOut, PhoneCall, Lock, ShieldCheck, Sprout, Store, Trash2, TrendingUp, UserRound, Wallet,
} from 'lucide-react'
import { api, ApiError, auth, currentSession, endSession, inr } from '../api/client'
import type { Account, Analysis, ConsentStatus, Ladder, LenderId, Offer } from '../api/types'
import KfsModal from '../components/KfsModal'
import { Logo, DemoButton } from '../components/site/Nav'
import { LangToggle, useLang, useT } from '../i18n'
import { go } from '../router'

type Page = 'home' | 'apply' | 'loan' | 'grow' | 'profile'
const APPROVED = new Set(['AUTO_APPROVED', 'APPROVED_FLEX_EDI', 'APPROVED_STARTER'])

export default function MerchantApp({ route, account }: { route: string; account: Account }) {
  const t = useT()
  const mid = currentSession()!.merchantId
  const page = (route.split('/')[2] || 'home') as Page
  const [consent, setConsent] = useState<ConsentStatus | null>(null)
  const [a, setA] = useState<Analysis | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true); setErr(null)
    try {
      const c = await api.consent(mid)
      setConsent(c)
      setA(c.active ? await api.analyze(mid) : null)
    } catch (e) { setErr(e instanceof ApiError ? e.message : t('Could not load. Check your internet.', 'लोड नहीं हुआ। इंटरनेट देखें।')) }
    finally { setLoading(false) }
  }, [mid]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { void load() }, [load])

  const first = account.name.split(' ')[0]
  const NAV: [Page, typeof Home, string][] = [
    ['home', Home, t('Home', 'होम')], ['loan', Wallet, t('My loan', 'मेरा लोन')],
    ['grow', Sprout, t('Grow limit', 'लिमिट बढ़ाएं')], ['profile', UserRound, t('Profile', 'प्रोफ़ाइल')],
  ]

  let body: ReactNode
  if (loading && !a) body = <Loading />
  else if (err) body = <Box><p className="text-red-700">{err}</p><button className="btn-dark mt-4" onClick={() => void load()}>{t('Try again', 'फिर से कोशिश करें')}</button></Box>
  else if (page === 'profile') body = <Profile account={account} consent={consent} onConsent={load} />
  else if (!consent?.active || !a) body = <NeedConsent mid={mid} onDone={load} />
  else if (page === 'apply') body = <Apply a={a} mid={mid} onDone={load} />
  else if (page === 'loan') body = <MyLoan a={a} />
  else if (page === 'grow') body = <Grow mid={mid} a={a} />
  else body = <HomePage a={a} mid={mid} first={first} onDone={load} />

  return (
    <div className="app-bg min-h-screen pb-24 md:pb-10">
      <header className="sticky top-0 z-30 border-b border-black/5 bg-white/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <Logo small />
          <nav className="ml-8 hidden gap-1 md:flex">
            {NAV.map(([id, Icon, label]) => (
              <a key={id} href={`#/app${id === 'home' ? '' : '/' + id}`} data-testid={`nav-${id}`}
                className={`flex items-center gap-2 rounded-full px-4 py-2 text-sm font-medium transition ${page === id ? 'bg-ink text-white' : 'text-ink/60 hover:bg-black/5 hover:text-ink'}`}>
                <Icon className="h-4 w-4" /> {label}
              </a>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <span className="hidden sm:block"><DemoButton /></span>
            <LangToggle />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6 md:py-8">{body}</main>
      {/* bottom tab bar on phones */}
      <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-black/5 bg-white/95 backdrop-blur md:hidden">
        {NAV.map(([id, Icon, label]) => (
          <a key={id} href={`#/app${id === 'home' ? '' : '/' + id}`} className={`flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium ${page === id ? 'text-violet' : 'text-ink/50'}`}>
            <Icon className="h-5 w-5" /> {label}
          </a>
        ))}
      </nav>
    </div>
  )
}

/* ---------------- building blocks ---------------- */
function Box({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`tile p-5 md:p-6 ${className}`}>{children}</div>
}
function Loading() {
  const t = useT()
  return (
    <div className="grid place-items-center py-32 text-ink/60">
      <Loader2 className="h-8 w-8 animate-spin text-violet" />
      <p className="mt-3 text-sm">{t('Checking your sales…', 'आपकी बिक्री देख रहे हैं…')}</p>
    </div>
  )
}
function PageTitle({ title, sub }: { title: string; sub?: string }) {
  return <div className="mb-6"><h1 className="headline text-3xl md:text-4xl">{title}</h1>{sub && <p className="mt-1.5 text-ink/60">{sub}</p>}</div>
}
const firstDate = (iso: string, lang: string) => new Date(iso).toLocaleDateString(lang === 'hi' ? 'hi-IN' : 'en-IN', { day: 'numeric', month: 'short' })

function NeedConsent({ mid, onDone }: { mid: string; onDone: () => void }) {
  const t = useT()
  const { lang } = useLang()
  const [busy, setBusy] = useState(false)
  return (
    <Box className="mx-auto max-w-lg text-center">
      <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-lilac"><Lock className="h-7 w-7 text-violet" /></span>
      <h2 className="mt-4 text-xl font-semibold text-ink">{t('We need your permission first', 'पहले आपकी इजाज़त चाहिए')}</h2>
      <p className="mt-2 text-sm text-ink/60">{t('To work out your loan limit we read your last 90 days of Soundbox sales. Only for credit, for 180 days, and you can withdraw any time.',
        'लोन लिमिट के लिए हम पिछले 90 दिन की Soundbox बिक्री देखते हैं। सिर्फ़ लोन के लिए, 180 दिन तक, और आप कभी भी वापस ले सकते हैं।')}</p>
      <button data-testid="give-consent" className="btn-grad mt-6" disabled={busy}
        onClick={async () => { setBusy(true); try { await api.toggleConsent(mid, 'grant', lang); onDone() } finally { setBusy(false) } }}>
        {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : t('Yes, I allow', 'हाँ, इजाज़त है')}
      </button>
    </Box>
  )
}

/* ---------------- HOME ---------------- */
function HomePage({ a, mid, first, onDone }: { a: Analysis; mid: string; first: string; onDone: () => void }) {
  const t = useT()
  const { lang } = useLang()
  const ok = APPROVED.has(a.decision)
  const sanction = a.active_sanction
  const po = a.proactive_offer
  const [bridge, setBridge] = useState(false)
  const hist = a.forecast.history.slice(-30)
  const total30 = hist.reduce((s, d) => s + d.actual, 0)

  return (
    <div className="space-y-5">
      <div>
        <p className="text-sm text-ink/50">{new Date().toLocaleDateString(lang === 'hi' ? 'hi-IN' : 'en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
        <h1 className="headline text-3xl md:text-4xl">{t(`Namaste, ${first}`, `नमस्ते, ${first} जी`)} 🙏</h1>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        {/* main offer card */}
        {sanction ? (
          <div className="hero-ink relative overflow-hidden rounded-[28px] p-6 text-white md:p-8" data-testid="active-loan-card">
            <div className="text-sm text-white/60">{t('Your loan is active', 'आपका लोन चालू है')}</div>
            <div className="mt-1 text-4xl font-semibold tracking-tight md:text-5xl">{inr(sanction.sanction_letter.principal_inr)}</div>
            <div className="mt-2 text-sm text-white/60">{sanction.lender_name}</div>
            <div className="mt-6 grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-2xl bg-white/10 p-3"><div className="text-white/50">{t('Repayment', 'किस्त')}</div><div className="font-semibold">{sanction.sanction_letter.flex_edi_pct}% {t('of daily sales', 'रोज़ की बिक्री का')}</div></div>
              <div className="rounded-2xl bg-white/10 p-3"><div className="text-white/50">{t('First deduction', 'पहली कटौती')}</div><div className="font-semibold">{firstDate(sanction.first_deduction_on, lang)}</div></div>
            </div>
            <a href="#/app/loan" className="btn mt-6 bg-white text-ink hover:bg-white/90">{t('See loan details', 'लोन की जानकारी देखें')} <ArrowRight className="h-4 w-4" /></a>
          </div>
        ) : ok ? (
          <div className="hero-ink relative overflow-hidden rounded-[28px] p-6 text-white md:p-8" data-testid="limit-card">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold"><BadgeCheck className="h-3.5 w-3.5 text-pink" /> {t('Pre-approved', 'प्री-अप्रूव्ड')}</span>
            <div className="mt-5 text-sm text-white/60">{t('You can get up to', 'आपको मिल सकता है')}</div>
            <div className="mt-1 text-5xl font-semibold tracking-tight md:text-6xl" data-testid="limit-amount">{inr(a.approved_limit)}</div>
            <div className="mt-3 max-w-sm text-sm text-white/60">
              {t(`Repay about ${a.flex_edi.inputs.flex_pct}% of each day's sales. ₹0 on a day with no sales.`, `हर दिन की बिक्री का लगभग ${a.flex_edi.inputs.flex_pct}% चुकाइए। बिना बिक्री वाले दिन ₹0।`)}
            </div>
            <a href="#/app/apply" data-testid="apply-cta" className="btn-grad mt-7">{t('Get money now', 'अभी पैसे लें')} <ArrowRight className="h-4 w-4" /></a>
          </div>
        ) : (
          <Declined a={a} />
        )}

        {/* side: bridge alert or sales */}
        <div className="space-y-5">
          {po.show_offer && po.offer && !sanction && (
            <div className="rounded-[28px] bg-amber-50 p-5 ring-1 ring-amber-200" data-testid="bridge-card">
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-800"><CalendarHeart className="h-5 w-5" />
                {a.forecast.crunch_in_days != null ? t(`Heads-up: money may run short in ${a.forecast.crunch_in_days} days`, `ध्यान दें: ${a.forecast.crunch_in_days} दिन में पैसे कम पड़ सकते हैं`) : t('Heads-up: money may run short soon', 'ध्यान दें: जल्द पैसे कम पड़ सकते हैं')}
              </div>
              <p className="mt-2 text-sm text-amber-900/70">{t('Supplier payments are due while sales look slower. Take a Bridge now and repay from your sales.', 'सप्लायर पेमेंट आने वाले हैं और बिक्री धीमी दिख रही है। अभी ब्रिज लीजिए, बिक्री से चुकाइए।')}</p>
              <div className="mt-4 flex items-end justify-between gap-3">
                <div><div className="text-3xl font-semibold tracking-tight text-ink">{inr(po.offer.amount_inr)}</div>
                  <div className="text-xs font-semibold text-emerald-700">{t('Processing fee ₹0', 'प्रोसेसिंग फ़ीस ₹0')}</div></div>
                <button data-testid="bridge-cta" className="btn-dark !py-2.5 text-sm" onClick={() => setBridge(true)}>{t('See offer', 'ऑफ़र देखें')}</button>
              </div>
            </div>
          )}
          <Box>
            <div className="flex items-baseline justify-between">
              <div className="text-sm font-semibold text-ink">{t('Your sales, last 30 days', 'पिछले 30 दिन की बिक्री')}</div>
              <div className="text-sm font-semibold text-violet">{inr(total30)}</div>
            </div>
            <div className="mt-3 h-28">
              <ResponsiveContainer>
                <AreaChart data={hist} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}>
                  <defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8b5cf6" stopOpacity={0.35} /><stop offset="1" stopColor="#ec4899" stopOpacity={0} /></linearGradient></defs>
                  <XAxis dataKey="date" hide />
                  <Tooltip formatter={(v) => inr(Number(v))} labelFormatter={(l) => firstDate(String(l), lang)} />
                  <Area dataKey="actual" type="monotone" stroke="#8b5cf6" strokeWidth={2} fill="url(#sg)" name={t('Sales', 'बिक्री')} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-2 text-xs text-ink/50">{t(`Open ${a.features.active_days} of the last 90 days`, `पिछले 90 में से ${a.features.active_days} दिन दुकान खुली`)}</div>
          </Box>
        </div>
      </div>

      {/* quick actions */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Quick href="#/app/grow" icon={Sprout} title={t('Grow your limit', 'लिमिट बढ़ाएं')} sub={t('See what unlocks the next level', 'अगला लेवल कैसे मिलेगा')} />
        <Quick href="#/app/loan" icon={TrendingUp} title={t('How repayment works', 'किस्त कैसे कटती है')} sub={t('₹0 on no-sale days, no penalty', 'बिना बिक्री ₹0, कोई पेनल्टी नहीं')} />
        <Quick href="tel:01204456456" icon={PhoneCall} title={t('Talk to us', 'हमसे बात करें')} sub={t('Help in Hindi, 9am–9pm', 'हिंदी में मदद, सुबह 9 – रात 9')} />
      </div>

      {bridge && po.offer && (
        <KfsModal merchantId={mid} lenderId={po.offer.lender_id} flexPct={null} amount={po.offer.amount_inr} product="bridge" initialLang={lang}
          onClose={() => setBridge(false)} onAccepted={onDone} />
      )}
    </div>
  )
}

function Quick({ href, icon: Icon, title, sub }: { href: string; icon: typeof Home; title: string; sub: string }) {
  return (
    <a href={href} className="tile flex items-center gap-4 p-5 transition hover:-translate-y-0.5 hover:shadow-lg">
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-lilac"><Icon className="h-5 w-5 text-violet" /></span>
      <span className="min-w-0 flex-1"><span className="block font-semibold text-ink">{title}</span><span className="block text-sm text-ink/55">{sub}</span></span>
      <ChevronRight className="h-5 w-5 text-ink/30" />
    </a>
  )
}

function Declined({ a }: { a: Analysis }) {
  const t = useT()
  const review = a.decision === 'PENDING_REVIEW'
  const tips = a.counterfactuals.slice(0, 3)
  return (
    <div className="tile rounded-[28px] p-6 md:p-8" data-testid="declined-card">
      <span className={`grid h-12 w-12 place-items-center rounded-2xl ${review ? 'bg-amber-50' : 'bg-lilac'}`}>
        {review ? <Loader2 className="h-6 w-6 text-amber-600" /> : <AlertTriangle className="h-6 w-6 text-violet" />}
      </span>
      <h2 className="mt-4 text-2xl font-semibold text-ink">
        {review ? t('We are checking a few details', 'हम कुछ जानकारी जांच रहे हैं') : t('Not yet. Here is how to get there', 'अभी नहीं। ऐसे मिल सकता है')}
      </h2>
      <p className="mt-2 text-ink/60">
        {review ? t('Our team will review your application within 2 working days. You don\'t need to do anything.', 'हमारी टीम 2 कामकाजी दिनों में देखेगी। आपको कुछ नहीं करना है।')
          : (a.rejection?.summary ?? t('Your sales history is not enough for a loan right now.', 'अभी आपकी बिक्री का रिकॉर्ड लोन के लिए काफ़ी नहीं है।'))}
      </p>
      {!review && tips.length > 0 && (
        <ul className="mt-5 space-y-2.5">
          {tips.map((c) => (
            <li key={c.feature} className="flex gap-3 rounded-2xl bg-mist p-3.5 text-sm text-ink/80"><Sprout className="mt-0.5 h-4 w-4 shrink-0 text-violet" />{c.action}</li>
          ))}
        </ul>
      )}
      {!review && <p className="mt-4 text-xs text-ink/45">{t('We check again automatically every week. Questions? Call 0120-4456456.', 'हम हर हफ़्ते अपने आप फिर से जांचते हैं। सवाल? 0120-4456456 पर कॉल करें।')}</p>}
    </div>
  )
}

/* ---------------- APPLY ---------------- */
function Apply({ a, mid, onDone }: { a: Analysis; mid: string; onDone: () => void }) {
  const t = useT()
  const { lang } = useLang()
  const offers = useMemo(() => a.offers.filter((o) => o.eligible).sort((x, y) => (x.all_in_apr_pct ?? 99) - (y.all_in_apr_pct ?? 99)), [a])
  const max = a.approved_limit
  const minAmt = Math.min(10000, max)
  const [amount, setAmount] = useState(max)
  const [lender, setLender] = useState<Offer | null>(offers[0] ?? null)
  const [kfs, setKfs] = useState(false)
  const [done, setDone] = useState(false)

  if (a.active_sanction) return <Box className="mx-auto max-w-lg text-center"><CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" /><p className="mt-3 font-semibold">{t('You already have an active loan.', 'आपका एक लोन पहले से चालू है।')}</p><a href="#/app/loan" className="btn-dark mt-4">{t('See my loan', 'मेरा लोन देखें')}</a></Box>
  if (!APPROVED.has(a.decision) || !offers.length) return <Declined a={a} />
  if (done) return (
    <Box className="mx-auto max-w-lg text-center">
      <CheckCircle2 className="mx-auto h-14 w-14 text-emerald-600" />
      <h2 className="mt-4 text-2xl font-semibold text-ink">{t('Loan approved!', 'लोन मंज़ूर!')}</h2>
      <p className="mt-2 text-ink/60">{t('The money goes straight from the lender to your bank account. You can cancel free within 3 days.', 'पैसा सीधे लेंडर से आपके बैंक खाते में आएगा। 3 दिन में मुफ़्त रद्द कर सकते हैं।')}</p>
      <a href="#/app/loan" className="btn-dark mt-6">{t('See my loan', 'मेरा लोन देखें')}</a>
    </Box>
  )

  const share = amount / (lender?.principal || max)
  const pctDaily = Math.min(a.flex_edi.inputs.flex_pct, lender?.max_flex_pct ?? 15)
  const perDay = Math.round(a.flex_edi.vs_fixed.avg_flex_per_day * share)
  const presets = [0.25, 0.5, 0.75, 1].map((f) => Math.max(minAmt, Math.round((max * f) / 1000) * 1000))

  return (
    <div className="mx-auto max-w-2xl">
      <PageTitle title={t('How much do you need?', 'कितने पैसे चाहिए?')} sub={t(`Anything up to ${inr(max)}. Take only what you need.`, `${inr(max)} तक कुछ भी। जितना ज़रूरी हो उतना ही लें।`)} />
      <Box>
        <div className="text-center">
          <div className="text-5xl font-semibold tracking-tight text-ink" data-testid="apply-amount">{inr(amount)}</div>
          <input type="range" min={minAmt} max={max} step={1000} value={amount} onChange={(e) => setAmount(Number(e.target.value))}
            className="mt-6 w-full accent-violet-600" aria-label={t('Loan amount', 'लोन की रकम')} />
          <div className="mt-1 flex justify-between text-xs text-ink/40"><span>{inr(minAmt)}</span><span>{inr(max)}</span></div>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {[...new Set(presets)].map((p) => (
              <button key={p} onClick={() => setAmount(p)} className={`rounded-full px-4 py-2 text-sm font-medium ring-1 ${amount === p ? 'bg-ink text-white ring-ink' : 'bg-white ring-black/10 text-ink/70'}`}>{inr(p)}</button>
            ))}
          </div>
        </div>
        <div className="mt-6 grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-2xl bg-lilac p-4"><div className="text-ink/55">{t('Daily repayment (approx.)', 'रोज़ की किस्त (लगभग)')}</div><div className="mt-0.5 text-lg font-semibold text-ink">{inr(perDay)}</div><div className="text-xs text-ink/50">{pctDaily}% {t('of that day\'s sales', 'उस दिन की बिक्री का')}</div></div>
          <div className="rounded-2xl bg-emerald-50 p-4"><div className="text-emerald-800/70">{t('No sales that day?', 'उस दिन बिक्री नहीं?')}</div><div className="mt-0.5 text-lg font-semibold text-emerald-800">₹0</div><div className="text-xs text-emerald-800/60">{t('no penalty, ever', 'कभी कोई पेनल्टी नहीं')}</div></div>
        </div>
      </Box>

      <h2 className="mt-8 mb-3 text-lg font-semibold text-ink">{t('Choose a lender', 'लेंडर चुनें')}</h2>
      <p className="-mt-2 mb-4 text-sm text-ink/55">{t('Sorted by total yearly cost (lowest first). Paytm does not get paid for ranking.', 'कुल सालाना ख़र्च के हिसाब से (सबसे कम पहले)। रैंकिंग के लिए Paytm को पैसे नहीं मिलते।')}</p>
      <div className="space-y-3">
        {offers.map((o, i) => (
          <button key={o.lender_id} onClick={() => setLender(o)} data-testid={`lender-${o.lender_id}`}
            className={`tile flex w-full items-center gap-4 p-4 text-left transition ${lender?.lender_id === o.lender_id ? 'ring-2 ring-violet' : 'hover:bg-white/70'}`}>
            {lender?.lender_id === o.lender_id ? <CheckCircle2 className="h-6 w-6 shrink-0 text-violet" /> : <Circle className="h-6 w-6 shrink-0 text-ink/20" />}
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 font-semibold text-ink">{o.lender_name}
                {i === 0 && <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">{t('Lowest cost', 'सबसे सस्ता')}</span>}</div>
              <div className="text-sm text-ink/55">{t('Fee', 'फ़ीस')} {inr(Math.round(o.processing_fee_inr * share))} · {t('money in', 'पैसा')} {o.disbursal_tat}</div>
            </div>
            <div className="text-right"><div className="text-lg font-semibold text-ink">{o.all_in_apr_pct?.toFixed(1)}%</div><div className="text-[11px] text-ink/45">{t('all-in yearly', 'कुल सालाना')}</div></div>
          </button>
        ))}
      </div>

      <div className="sticky bottom-16 -mx-4 mt-6 bg-gradient-to-t from-mist via-mist to-transparent px-4 pb-3 pt-8 md:bottom-0">
        <button data-testid="review-kfs" className="btn-grad w-full !py-4" disabled={!lender} onClick={() => setKfs(true)}>
          {t('Review all charges & sign', 'सारे चार्ज देखें और साइन करें')} <ArrowRight className="h-4 w-4" />
        </button>
      </div>
      <p className="mt-3 text-center text-xs text-ink/45">{t('Next you see the Key Fact Statement: every rupee, before you agree.', 'आगे Key Fact Statement दिखेगा: हर रुपया, आपकी हाँ से पहले।')}</p>

      {kfs && lender && (
        <KfsModal merchantId={mid} lenderId={lender.lender_id as LenderId} flexPct={pctDaily} amount={amount} initialLang={lang}
          onClose={() => setKfs(false)} onAccepted={() => { setDone(true); onDone() }} />
      )}
    </div>
  )
}

/* ---------------- MY LOAN ---------------- */
function MyLoan({ a }: { a: Analysis }) {
  const t = useT()
  const { lang } = useLang()
  const s = a.active_sanction
  const v = a.flex_edi.vs_fixed
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <PageTitle title={t('My loan', 'मेरा लोन')} />
      {s ? (
        <Box>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><div className="text-sm text-ink/55">{s.lender_name}</div><div className="text-4xl font-semibold tracking-tight text-ink">{inr(s.sanction_letter.principal_inr)}</div></div>
            <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">{t('Active', 'चालू')}</span>
          </div>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            <Row k={t('Repayment', 'किस्त')} v={`${s.sanction_letter.flex_edi_pct}% ${t('of daily sales', 'रोज़ की बिक्री का')}`} />
            <Row k={t('First deduction', 'पहली कटौती')} v={firstDate(s.first_deduction_on, lang)} />
            <Row k={t('All-in yearly cost', 'कुल सालाना ख़र्च')} v={`${s.sanction_letter.all_in_apr_pct}%`} />
            <Row k={t('Expected total to repay', 'कुल चुकाना (अनुमान)')} v={inr(s.sanction_letter.expected_total_payable_inr)} />
            <Row k={t('Free cancellation until', 'मुफ़्त रद्द करने की आख़िरी तारीख़')} v={firstDate(s.cooling_off_ends, lang)} />
            <Row k={t('Loan ID', 'लोन ID')} v={s.sanction_id} />
          </div>
          <p className="mt-5 rounded-2xl bg-lilac p-4 text-sm text-ink/70">{t('To cancel during the free period or close early, call 0120-4456456. Early closure has no extra charge.', 'मुफ़्त अवधि में रद्द करने या जल्दी बंद करने के लिए 0120-4456456 पर कॉल करें। जल्दी बंद करने पर कोई अतिरिक्त चार्ज नहीं।')}</p>
        </Box>
      ) : (
        <Box className="text-center">
          <Wallet className="mx-auto h-10 w-10 text-ink/25" />
          <p className="mt-3 font-semibold text-ink">{t('No active loan', 'कोई चालू लोन नहीं')}</p>
          {APPROVED.has(a.decision) && <a href="#/app/apply" className="btn-dark mt-4">{t('Get money now', 'अभी पैसे लें')}</a>}
        </Box>
      )}
      <Box>
        <h2 className="text-lg font-semibold text-ink">{t('How repayment works', 'किस्त कैसे कटती है')}</h2>
        <ul className="mt-4 space-y-3 text-sm text-ink/75">
          {[
            t('A small % of each day\'s Soundbox sales is set aside automatically. You don\'t need to remember a date.', 'हर दिन की Soundbox बिक्री का छोटा % अपने आप कटता है। कोई तारीख़ याद नहीं रखनी।'),
            t('No sales that day = ₹0 that day. There is a daily maximum, so a big sale day is never wiped out.', 'उस दिन बिक्री नहीं = उस दिन ₹0। रोज़ की ऊपरी सीमा है, इसलिए बड़ी बिक्री वाला दिन पूरा नहीं कटता।'),
            t('A slow day is not a missed payment: it moves forward, with no penalty and no bounce charge.', 'कम बिक्री वाला दिन चूक नहीं है: बाकी आगे बढ़ जाता है, कोई पेनल्टी या बाउंस चार्ज नहीं।'),
            t(`For your shop: about ${inr(v.avg_flex_per_day)} a day on average, vs a fixed EMI of ${inr(v.fixed_edi)} a day.`, `आपकी दुकान के लिए: औसतन लगभग ${inr(v.avg_flex_per_day)} रोज़, जबकि फ़िक्स्ड EMI ${inr(v.fixed_edi)} रोज़।`),
          ].map((x, i) => <li key={i} className="flex gap-3"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-violet" />{x}</li>)}
        </ul>
      </Box>
    </div>
  )
}
function Row({ k, v }: { k: string; v: string }) {
  return <div className="rounded-2xl bg-mist p-3.5"><div className="text-xs text-ink/50">{k}</div><div className="mt-0.5 font-semibold text-ink break-all">{v}</div></div>
}

/* ---------------- GROW (ladder) ---------------- */
function Grow({ mid, a }: { mid: string; a: Analysis }) {
  const t = useT()
  const [l, setL] = useState<Ladder | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api.ladder(mid).then(setL).catch((e) => setErr(String(e))) }, [mid])
  if (err) return <Box>{err}</Box>
  if (!l) return <Loading />
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <PageTitle title={t('Grow your limit', 'अपनी लिमिट बढ़ाएं')} sub={t('Do these and your limit goes up automatically. No new application.', 'ये करिए और लिमिट अपने आप बढ़ेगी। नया आवेदन नहीं।')} />
      {!l.eligible ? (
        <Box><p className="text-ink/70">{l.reason ?? t('Get your first loan to start climbing.', 'शुरुआत के लिए पहला लोन लें।')}</p>
          {APPROVED.has(a.decision) && <a href="#/app/apply" className="btn-dark mt-4">{t('Get money now', 'अभी पैसे लें')}</a>}</Box>
      ) : (
        <>
          <div className="grad-card rounded-[28px] p-6 md:p-8">
            <div className="text-sm text-ink/55">{t('Your level now', 'अभी आपका लेवल')}</div>
            <div className="mt-1 flex flex-wrap items-baseline gap-3"><span className="text-3xl font-semibold text-ink">{l.current?.name ?? '—'}</span><span className="text-xl font-semibold text-violet">{l.current ? inr(l.current.amount_inr) : ''}</span></div>
            {l.status === 'PAUSED' && <div className="mt-3 rounded-2xl bg-white/70 p-3 text-sm text-amber-800">{t('Paused because sales dipped. Your progress is saved, not lost.', 'बिक्री कम होने से रुका है। आपकी प्रगति सेव है, खोई नहीं।')}</div>}
            {l.next && <div className="mt-4 text-sm text-ink/60">{t('Next level', 'अगला लेवल')}: <b className="text-ink">{l.next.name} · {inr(l.next.amount_inr)}</b></div>}
          </div>
          {l.next && (
            <Box>
              <h2 className="font-semibold text-ink">{t('To reach the next level', 'अगले लेवल के लिए')}</h2>
              <ul className="mt-4 space-y-4">
                {l.next.criteria.map((c) => (
                  <li key={c.id}>
                    <div className="flex items-center gap-2.5 text-sm">
                      {c.met ? <CheckCircle2 className="h-5 w-5 text-emerald-600" /> : <Circle className="h-5 w-5 text-ink/25" />}
                      <span className={c.met ? 'text-ink/50 line-through' : 'text-ink'}>{c.label}</span>
                    </div>
                    {!c.met && <div className="ml-7.5 mt-2 h-2 rounded-full bg-lilac"><div className="h-full rounded-full grad-violet" style={{ width: `${Math.min(100, c.progress_pct)}%` }} /></div>}
                  </li>
                ))}
              </ul>
            </Box>
          )}
          <Box>
            <h2 className="font-semibold text-ink">{t('All levels', 'सभी लेवल')}</h2>
            <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
              {l.rungs.map((r) => (
                <div key={r.rung} className={`min-w-[120px] flex-1 rounded-2xl p-3.5 ${l.current?.rung === r.rung ? 'bg-ink text-white' : (l.current && r.rung < l.current.rung) ? 'bg-lilac text-ink' : 'bg-mist text-ink/60'}`}>
                  <div className="text-xs opacity-70">{r.name}</div><div className="mt-0.5 font-semibold">{inr(r.amount_inr)}</div>
                </div>
              ))}
            </div>
          </Box>
        </>
      )}
    </div>
  )
}

/* ---------------- PROFILE ---------------- */
function Profile({ account, consent, onConsent }: {account: Account; consent: ConsentStatus | null; onConsent: () => void }) {
  const t = useT()
  const { lang } = useLang()
  const mid = currentSession()!.merchantId
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const b = account.business
  const logout = () => { endSession(); go('/') }
  const toggle = async () => {
    if (consent?.active && !window.confirm(t('Withdraw permission? We will stop reading your sales and cannot show loan offers.', 'इजाज़त वापस लें? हम बिक्री देखना बंद कर देंगे और लोन ऑफ़र नहीं दिखा पाएंगे।'))) return
    setBusy(true)
    try { await api.toggleConsent(mid, consent?.active ? 'revoke' : 'grant', lang); onConsent() } catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const download = async () => {
    const d = await auth.myData()
    const url = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' }))
    const el = document.createElement('a'); el.href = url; el.download = 'my-pulsecredit-data.json'; el.click(); URL.revokeObjectURL(url)
  }
  const erase = async () => {
    if (!window.confirm(t('Delete your data? This cannot be undone.', 'अपना डेटा मिटाएं? यह वापस नहीं होगा।'))) return
    try { await auth.erase(); endSession(); go('/') } catch (e) { setMsg(e instanceof ApiError ? e.message : String(e)) }
  }
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <PageTitle title={t('Profile', 'प्रोफ़ाइल')} />
      <Box>
        <div className="flex items-center gap-4">
          <span className="grid h-14 w-14 place-items-center rounded-2xl grad-violet text-xl font-semibold text-white">{account.name[0]}</span>
          <div><div className="text-lg font-semibold text-ink">{account.name}</div><div className="text-sm text-ink/55">{account.mobile_masked}</div></div>
        </div>
        {b && <div className="mt-5 flex gap-3 rounded-2xl bg-mist p-4 text-sm"><Store className="h-5 w-5 text-violet" /><div><div className="font-semibold text-ink">{b.business}</div><div className="text-ink/55">{b.category} · {b.city}{b.soundbox_id ? ` · ${b.soundbox_id}` : ''}</div></div></div>}
      </Box>
      <Box>
        <Setting icon={Languages} title={t('Language', 'भाषा')} right={<LangToggle />} />
        <Setting icon={ShieldCheck} title={t('Permission to read sales', 'बिक्री देखने की इजाज़त')}
          sub={consent?.active ? t('On · used only for your loan limit', 'चालू · सिर्फ़ लोन लिमिट के लिए') : t('Off', 'बंद')}
          right={<button data-testid="consent-toggle" disabled={busy} onClick={() => void toggle()} className={consent?.active ? 'btn-light !py-2 text-sm' : 'btn-dark !py-2 text-sm'}>{consent?.active ? t('Withdraw', 'वापस लें') : t('Allow', 'इजाज़त दें')}</button>} />
        <Setting icon={Download} title={t('Download my data', 'मेरा डेटा डाउनलोड करें')} right={<button onClick={() => void download()} className="btn-light !py-2 text-sm">{t('Download', 'डाउनलोड')}</button>} />
        <Setting icon={Trash2} title={t('Delete my data', 'मेरा डेटा मिटाएं')} sub={t('Not possible while a loan is active', 'चालू लोन के दौरान संभव नहीं')} right={<button onClick={() => void erase()} className="btn-light !py-2 text-sm text-red-600">{t('Delete', 'मिटाएं')}</button>} />
        {msg && <p className="mt-3 text-sm text-red-600">{msg}</p>}
      </Box>
      <button data-testid="logout" onClick={logout} className="btn-light w-full"><LogOut className="h-4 w-4" /> {t('Log out', 'लॉग आउट')}</button>
    </div>
  )
}
function Setting({ icon: Icon, title, sub, right }: { icon: typeof Home; title: string; sub?: string; right: ReactNode }) {
  return (
    <div className="flex items-center gap-3.5 border-b border-black/5 py-4 first:pt-0 last:border-0 last:pb-0">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-lilac"><Icon className="h-5 w-5 text-violet" /></span>
      <div className="min-w-0 flex-1"><div className="font-medium text-ink">{title}</div>{sub && <div className="text-sm text-ink/50">{sub}</div>}</div>
      {right}
    </div>
  )
}
