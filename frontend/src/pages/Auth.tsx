import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Info, KeyRound, Loader2, MessageSquareText, Smartphone, UserRound } from 'lucide-react'
import { ApiError, auth, startSession } from '../api/client'
import type { Session } from '../api/types'
import { LangToggle, useLang, useT } from '../i18n'
import { go } from '../router'
import { DemoButton, Logo } from '../components/site/Nav'

/* ---------- shared layout ---------- */
export function AuthShell({ title, sub, step, total, onBack, children }: {
  title: string; sub?: string; step?: number; total?: number; onBack?: () => void; children: ReactNode
}) {
  const t = useT()
  return (
    <div className="grid min-h-screen md:grid-cols-[1fr_1.1fr]">
      <aside className="hero-ink relative hidden flex-col justify-between overflow-hidden p-10 md:flex">
        <Logo dark />
        <div>
          <div className="headline text-5xl leading-[1.05] text-white">{t('A loan that moves', 'ऐसा लोन जो आपकी')}<br />{t('with your sales', 'बिक्री के साथ चले')}</div>
          <ul className="mt-8 space-y-3 text-sm text-white/70">
            <li>✓ {t('₹0 repayment on a no-sale day', 'बिना बिक्री वाले दिन ₹0 किस्त')}</li>
            <li>✓ {t('Every charge shown before you sign', 'साइन करने से पहले हर चार्ज दिखाया जाता है')}</li>
            <li>✓ {t('Your data is used only with your permission', 'आपका डेटा सिर्फ़ आपकी इजाज़त से')}</li>
          </ul>
        </div>
        <div className="text-xs text-white/40">{t('Loans by RBI-registered NBFCs · Paytm is the service provider', 'RBI रजिस्टर्ड NBFC से लोन · Paytm सर्विस प्रोवाइडर')}</div>
      </aside>
      <main className="flex flex-col bg-white">
        <div className="flex items-center gap-2 px-5 py-4">
          <span className="md:hidden"><Logo small /></span>
          <div className="ml-auto flex items-center gap-2"><DemoButton /><LangToggle /></div>
        </div>
        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-5 pb-16">
          {onBack && (
            <button onClick={onBack} className="mb-6 inline-flex w-fit items-center gap-1.5 text-sm text-ink/60 hover:text-ink">
              <ArrowLeft className="h-4 w-4" /> {t('Back', 'पीछे')}
            </button>
          )}
          {total && (
            <div className="mb-6 flex gap-1.5" aria-label={`${step}/${total}`}>
              {Array.from({ length: total }, (_, i) => (
                <div key={i} className={`h-1.5 flex-1 rounded-full ${i < (step ?? 0) ? 'grad-violet' : 'bg-lilac-2'}`} />
              ))}
            </div>
          )}
          <h1 className="headline text-[32px] leading-tight">{title}</h1>
          {sub && <p className="mt-2 text-[15px] text-ink/60">{sub}</p>}
          <div className="fadeup mt-8">{children}</div>
        </div>
      </main>
    </div>
  )
}

export function Err({ msg }: { msg: string | null }) {
  if (!msg) return null
  return <div role="alert" className="mt-4 rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700">{msg}</div>
}

const errText = (e: unknown) => (e instanceof ApiError ? e.message : 'Network problem. Please check your internet and try again.')

function MobileInput({ value, onChange, autoFocus }: { value: string; onChange: (v: string) => void; autoFocus?: boolean }) {
  const t = useT()
  return (
    <label className="block">
      <span className="label">{t('Mobile number', 'मोबाइल नंबर')}</span>
      <div className="flex items-center rounded-2xl border border-black/10 bg-white focus-within:border-violet focus-within:ring-4 focus-within:ring-violet/15">
        <span className="flex items-center gap-1.5 border-r border-black/10 px-4 py-3.5 text-ink/60"><Smartphone className="h-4 w-4" />+91</span>
        <input data-testid="mobile" autoFocus={autoFocus} inputMode="numeric" autoComplete="tel-national" maxLength={10} value={value}
          onChange={(e) => onChange(e.target.value.replace(/\D/g, ''))} placeholder="98XXXXXXXX"
          className="min-w-0 flex-1 bg-transparent px-4 py-3.5 text-[17px] tracking-wider outline-none" />
      </div>
    </label>
  )
}

/** Boxes for an OTP / MPIN: one digit each, paste-friendly, auto-advance. */
export function CodeInput({ length, value, onChange, secret = false, testid, autoFocus }: {
  length: number; value: string; onChange: (v: string) => void; secret?: boolean; testid?: string; autoFocus?: boolean
}) {
  const refs = useRef<(HTMLInputElement | null)[]>([])
  useEffect(() => { if (autoFocus) refs.current[0]?.focus() }, [autoFocus])
  const set = (i: number, d: string) => {
    const digits = d.replace(/\D/g, '')
    if (digits.length > 1) { onChange(digits.slice(0, length)); refs.current[Math.min(digits.length, length) - 1]?.focus(); return }
    const arr = value.padEnd(length, ' ').split('')
    arr[i] = digits || ' '
    onChange(arr.join('').trimEnd().replace(/ /g, ''))
    if (digits && i < length - 1) refs.current[i + 1]?.focus()
  }
  return (
    <div className="flex gap-2.5" data-testid={testid}>
      {Array.from({ length }, (_, i) => (
        <input key={i} ref={(el) => { refs.current[i] = el }} inputMode="numeric" maxLength={length} aria-label={`digit ${i + 1}`}
          type={secret ? 'password' : 'text'} value={value[i] ?? ''} autoComplete={secret ? 'off' : 'one-time-code'}
          onChange={(e) => set(i, e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Backspace' && !value[i] && i > 0) refs.current[i - 1]?.focus() }}
          className="h-14 w-full min-w-0 rounded-2xl border border-black/10 text-center text-2xl font-semibold outline-none focus:border-violet focus:ring-4 focus:ring-violet/15" />
      ))}
    </div>
  )
}

function SmsStubNote({ code }: { code?: string }) {
  const t = useT()
  if (!code) return null
  return (
    <div className="mb-5 flex gap-3 rounded-2xl bg-amber-50 p-4 text-sm text-amber-900 ring-1 ring-amber-200" data-testid="dev-otp">
      <MessageSquareText className="mt-0.5 h-5 w-5 shrink-0" />
      <div>
        <b>{t('Test mode SMS', 'टेस्ट मोड SMS')}:</b> {t('your OTP is', 'आपका OTP है')} <b className="tracking-widest">{code}</b>
        <div className="mt-0.5 text-xs text-amber-800/80">{t('In the live app this arrives only by SMS.', 'असली ऐप में यह सिर्फ़ SMS से आता है।')}</div>
      </div>
    </div>
  )
}

function useResend() {
  const [left, setLeft] = useState(30)
  useEffect(() => {
    if (left <= 0) return
    const id = setTimeout(() => setLeft((s) => s - 1), 1000)
    return () => clearTimeout(id)
  }, [left])
  return { left, reset: () => setLeft(30) }
}

const done = (s: Session) => {
  startSession(s)
  go(s.account.onboarded ? '/app' : '/onboarding')
}

/* ---------- sign up: mobile → OTP → name + MPIN ---------- */
export function Signup() {
  const t = useT()
  const { lang } = useLang()
  const pre = new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('m') ?? ''
  const [step, setStep] = useState(1)
  const [mobile, setMobile] = useState(pre)
  const [otp, setOtp] = useState('')
  const [devOtp, setDevOtp] = useState<string>()
  const [name, setName] = useState('')
  const [mpin, setMpin] = useState('')
  const [mpin2, setMpin2] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const resend = useResend()

  const send = async () => {
    setBusy(true); setErr(null)
    try {
      const r = await auth.sendOtp(mobile)
      setDevOtp(r.dev_otp); setOtp(''); resend.reset(); setStep(2)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'ACCOUNT_EXISTS') setErr(t('This number already has an account. Please log in.', 'इस नंबर का खाता पहले से है। कृपया लॉग इन करें।'))
      else setErr(errText(e))
    } finally { setBusy(false) }
  }
  const create = async () => {
    if (mpin !== mpin2) { setErr(t('The two MPINs do not match.', 'दोनों MPIN एक जैसे नहीं हैं।')); return }
    if (/^(\d)\1{3}$/.test(mpin) || ['1234', '4321', '0000'].includes(mpin)) { setErr(t('Choose a less obvious MPIN (not 1234 or 1111).', 'आसान MPIN न रखें (1234 या 1111 नहीं)।')); return }
    setBusy(true); setErr(null)
    try { done(await auth.signup(mobile, otp, name.trim(), mpin, lang)) } catch (e) {
      if (e instanceof ApiError && e.code?.startsWith('OTP_')) { setStep(2); setOtp('') }
      setErr(errText(e))
    } finally { setBusy(false) }
  }

  if (step === 1) return (
    <AuthShell step={1} total={3} title={t('Create your account', 'अपना खाता बनाएं')} sub={t('We\'ll send a 6-digit OTP to this number.', 'इस नंबर पर 6 अंकों का OTP भेजेंगे।')}>
      <form onSubmit={(e) => { e.preventDefault(); void send() }}>
        <MobileInput value={mobile} onChange={setMobile} autoFocus />
        <Err msg={err} />
        <button data-testid="send-otp" className="btn-dark mt-6 w-full" disabled={!/^[6-9]\d{9}$/.test(mobile) || busy}>
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <>{t('Send OTP', 'OTP भेजें')} <ArrowRight className="h-4 w-4" /></>}
        </button>
        <p className="mt-6 text-center text-sm text-ink/60">{t('Already have an account?', 'पहले से खाता है?')} <a href="#/login" className="font-semibold text-violet">{t('Log in', 'लॉग इन करें')}</a></p>
        <p className="mt-6 text-center text-xs text-ink/40">{t('By continuing you agree to the Terms and Privacy Notice.', 'आगे बढ़कर आप शर्तें और प्राइवेसी नोटिस मानते हैं।')}</p>
      </form>
    </AuthShell>
  )

  if (step === 2) return (
    <AuthShell step={2} total={3} onBack={() => setStep(1)} title={t('Enter the OTP', 'OTP डालें')}
      sub={t(`Sent to +91 ${mobile.slice(0, 2)}******${mobile.slice(-2)}`, `+91 ${mobile.slice(0, 2)}******${mobile.slice(-2)} पर भेजा गया`)}>
      <SmsStubNote code={devOtp} />
      <form onSubmit={(e) => { e.preventDefault(); if (otp.length === 6) { setErr(null); setStep(3) } }}>
        <CodeInput length={6} value={otp} onChange={setOtp} testid="otp" autoFocus />
        <Err msg={err} />
        <button data-testid="verify-otp" className="btn-dark mt-6 w-full" disabled={otp.length !== 6}>{t('Continue', 'आगे बढ़ें')} <ArrowRight className="h-4 w-4" /></button>
        <div className="mt-5 text-center text-sm text-ink/60">
          {resend.left > 0 ? t(`Resend OTP in ${resend.left}s`, `${resend.left} सेकंड में दोबारा भेजें`)
            : <button type="button" onClick={() => void send()} className="font-semibold text-violet">{t('Resend OTP', 'OTP दोबारा भेजें')}</button>}
        </div>
      </form>
    </AuthShell>
  )

  return (
    <AuthShell step={3} total={3} onBack={() => setStep(2)} title={t('Your name and MPIN', 'आपका नाम और MPIN')}
      sub={t('The MPIN is a 4-digit code you will use to log in. Never share it, not even with Paytm staff.', 'MPIN 4 अंकों का कोड है जिससे आप लॉग इन करेंगे। इसे किसी को न बताएं, Paytm स्टाफ़ को भी नहीं।')}>
      <form onSubmit={(e) => { e.preventDefault(); void create() }} className="space-y-5">
        <label className="block">
          <span className="label">{t('Full name (as on your PAN / Aadhaar)', 'पूरा नाम (PAN / आधार जैसा)')}</span>
          <div className="relative">
            <UserRound className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-ink/40" />
            <input data-testid="name" className="field pl-11" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoComplete="name" placeholder={t('e.g. Sunita Devi', 'जैसे सुनीता देवी')} />
          </div>
        </label>
        <div><span className="label">{t('Set MPIN', 'MPIN बनाएं')}</span><CodeInput length={4} value={mpin} onChange={setMpin} secret testid="mpin" /></div>
        <div><span className="label">{t('Enter MPIN again', 'MPIN दोबारा डालें')}</span><CodeInput length={4} value={mpin2} onChange={setMpin2} secret testid="mpin2" /></div>
        <Err msg={err} />
        <button data-testid="create-account" className="btn-grad w-full" disabled={name.trim().length < 2 || mpin.length !== 4 || mpin2.length !== 4 || busy}>
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <>{t('Create account', 'खाता बनाएं')} <ArrowRight className="h-4 w-4" /></>}
        </button>
      </form>
    </AuthShell>
  )
}

/* ---------- log in: mobile + MPIN ---------- */
export function Login() {
  const t = useT()
  const [mobile, setMobile] = useState('')
  const [mpin, setMpin] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const submit = async () => {
    setBusy(true); setErr(null)
    try { done(await auth.login(mobile, mpin)) } catch (e) {
      setMpin('')
      setErr(e instanceof ApiError && e.status === 401 ? t('Mobile number or MPIN is wrong.', 'मोबाइल नंबर या MPIN गलत है।') + (e.message.includes('Next try') ? ' ' + e.message.split('. ').pop() : '') : errText(e))
    } finally { setBusy(false) }
  }
  return (
    <AuthShell title={t('Welcome back', 'फिर से स्वागत है')} sub={t('Log in with your mobile number and MPIN.', 'मोबाइल नंबर और MPIN से लॉग इन करें।')}>
      <form onSubmit={(e) => { e.preventDefault(); void submit() }} className="space-y-5">
        <MobileInput value={mobile} onChange={setMobile} autoFocus />
        <div>
          <div className="flex items-center justify-between"><span className="label">MPIN</span>
            <a href="#/forgot" className="mb-1.5 text-sm font-medium text-violet">{t('Forgot MPIN?', 'MPIN भूल गए?')}</a></div>
          <CodeInput length={4} value={mpin} onChange={setMpin} secret testid="login-mpin" />
        </div>
        <Err msg={err} />
        <button data-testid="login-submit" className="btn-dark w-full" disabled={!/^[6-9]\d{9}$/.test(mobile) || mpin.length !== 4 || busy}>
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <>{t('Log in', 'लॉग इन')} <ArrowRight className="h-4 w-4" /></>}
        </button>
        <p className="text-center text-sm text-ink/60">{t('New to PulseCredit?', 'PulseCredit पर नए हैं?')} <a href="#/signup" className="font-semibold text-violet">{t('Create account', 'खाता बनाएं')}</a></p>
      </form>
      <div className="mt-8 flex gap-3 rounded-2xl bg-lilac p-4 text-sm text-ink/70">
        <Info className="mt-0.5 h-5 w-5 shrink-0 text-violet" />
        <span>{t('Just looking? Open the demo from the top bar to explore with sample shops.', 'बस देखना है? ऊपर "डेमो देखें" से नमूना दुकानों के साथ देखिए।')}</span>
      </div>
    </AuthShell>
  )
}

/* ---------- forgot MPIN: mobile → OTP + new MPIN ---------- */
export function Forgot() {
  const t = useT()
  const [step, setStep] = useState(1)
  const [mobile, setMobile] = useState('')
  const [otp, setOtp] = useState('')
  const [devOtp, setDevOtp] = useState<string>()
  const [mpin, setMpin] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const send = async () => {
    setBusy(true); setErr(null)
    try { const r = await auth.sendOtp(mobile, 'reset'); setDevOtp(r.dev_otp); setStep(2) } catch (e) {
      setErr(e instanceof ApiError && e.code === 'NO_ACCOUNT' ? t('No account with this number. Please sign up.', 'इस नंबर का कोई खाता नहीं। कृपया साइन अप करें।') : errText(e))
    } finally { setBusy(false) }
  }
  const reset = async () => {
    setBusy(true); setErr(null)
    try { done(await auth.resetMpin(mobile, otp, mpin)) } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  if (step === 1) return (
    <AuthShell onBack={() => go('/login')} title={t('Reset your MPIN', 'MPIN बदलें')} sub={t('We\'ll send an OTP to your registered number.', 'आपके रजिस्टर्ड नंबर पर OTP भेजेंगे।')}>
      <form onSubmit={(e) => { e.preventDefault(); void send() }}>
        <MobileInput value={mobile} onChange={setMobile} autoFocus />
        <Err msg={err} />
        <button className="btn-dark mt-6 w-full" disabled={!/^[6-9]\d{9}$/.test(mobile) || busy}>{t('Send OTP', 'OTP भेजें')}</button>
      </form>
    </AuthShell>
  )
  return (
    <AuthShell onBack={() => setStep(1)} title={t('OTP and new MPIN', 'OTP और नया MPIN')}>
      <SmsStubNote code={devOtp} />
      <form onSubmit={(e) => { e.preventDefault(); void reset() }} className="space-y-5">
        <div><span className="label">OTP</span><CodeInput length={6} value={otp} onChange={setOtp} autoFocus /></div>
        <div><span className="label flex items-center gap-1.5"><KeyRound className="h-4 w-4" />{t('New MPIN', 'नया MPIN')}</span><CodeInput length={4} value={mpin} onChange={setMpin} secret /></div>
        <Err msg={err} />
        <button className="btn-dark w-full" disabled={otp.length !== 6 || mpin.length !== 4 || busy}>{t('Save and log in', 'सेव करें और लॉग इन')}</button>
      </form>
    </AuthShell>
  )
}
