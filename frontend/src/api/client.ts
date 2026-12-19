import type {
  Account, Session,
  Analysis, AuditResponse, CheckoutAcceptResult, CheckoutCategory, CheckoutPreapproved, CheckoutResult, ConsentStatus, Economics, EconomicsInput,
  CollectionsRun, FlexSim, Forecast, Ladder, LadderPolicy, NudgeReport, ProactiveOffer, ReviewQueue, FraudGraph, Kfs, KfsAcceptResult, LenderId, MerchantId, Persona, Role, SubjectId,
} from './types'

/** Error with the HTTP status, so views can show a 403 (RBAC / consent) differently from a crash. */
export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

let currentRole: Role = 'MERCHANT'
let currentMerchant: SubjectId = 'kirana_ramesh'
export const setRole = (r: Role) => { currentRole = r }
export const setPrincipal = (id: SubjectId) => { currentMerchant = id }

/* ---------- demo login (F7) ----------
 * The server ignores any X-Role header; every call carries a short-lived JWT for the person acting.
 * The demo persona picker logs in with the demo PIN behind the scenes so the demo stays one click.
 * In production the Paytm app session / OIDC issues the token and the demo login endpoint is disabled. */
const DEMO_PIN = '1234'
const SUBJECTS: readonly string[] = ['kirana_ramesh', 'electronics_priya', 'fraud_vikram', 'consumer_arjun']
const tokens = new Map<string, { token: string; exp: number }>()
export const STAFF = 'risk.officer.1'
export const STAFF_2 = 'risk.officer.2'

async function tokenFor(user: string): Promise<string> {
  const hit = tokens.get(user)
  if (hit && hit.exp > Date.now() + 30_000) return hit.token
  const res = await fetch('/api/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: user, pin: DEMO_PIN }),
  })
  if (!res.ok) throw new ApiError(res.status, 'Demo login failed')
  const j = await res.json() as { access_token: string; expires_in: number }
  tokens.set(user, { token: j.access_token, exp: Date.now() + j.expires_in * 1000 })
  return j.access_token
}

/* ---------- real user session (mobile + MPIN) ----------
 * When a signed-up merchant is logged in, every call carries THEIR token and nothing else; the demo persona
 * logins above are used only inside the Demo area. The token lives in sessionStorage (closes with the tab). */
const SESSION_KEY = 'pulse.session'
let session: { token: string; exp: number; merchantId: string } | null = (() => {
  try {
    const s = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null')
    return s && s.exp > Date.now() ? s : null
  } catch { return null }
})()
let onExpired: (() => void) | null = null
export const onSessionExpired = (fn: () => void) => { onExpired = fn }
export const currentSession = () => session
export function startSession(s: Session) {
  session = { token: s.access_token, exp: Date.now() + s.expires_in * 1000, merchantId: s.merchant_id }
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
}
export function endSession() { session = null; sessionStorage.removeItem(SESSION_KEY) }
let demoMode = false
export const setDemoMode = (on: boolean) => { demoMode = on }

async function publicPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  return parse<T>(res)
}

async function parse<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = (data as { detail?: unknown }).detail
    let msg = `HTTP ${res.status}`
    let code: string | undefined
    if (typeof d === 'string') msg = d
    else if (Array.isArray(d)) msg = d.map((e: { msg?: string }) => e.msg).join('; ')
    else if (d && typeof d === 'object') {
      msg = (d as { message?: string }).message ?? msg
      code = (d as { code?: string }).code
    }
    throw new ApiError(res.status, msg, code)
  }
  return data as T
}

export const auth = {
  sendOtp: (mobile: string, purpose: 'signup' | 'reset' = 'signup') =>
    publicPost<{ sent: boolean; expires_in: number; dev_otp?: string }>('/api/auth/otp/send', { mobile, purpose }),
  signup: (mobile: string, otp: string, name: string, mpin: string, language: 'en' | 'hi') =>
    publicPost<Session>('/api/auth/signup', { mobile, otp, name, mpin, language }),
  login: (mobile: string, mpin: string) => publicPost<Session>('/api/auth/login-mobile', { mobile, mpin }),
  resetMpin: (mobile: string, otp: string, mpin: string) => publicPost<Session>('/api/auth/mpin/reset', { mobile, otp, mpin }),
  me: () => request<{ sub: string; account?: Account }>('GET', '/api/auth/me'),
  linkBusiness: (b: { business: string; category_key: string; city: string; sales_band: string; soundbox_id?: string }) =>
    request<{ account: Account }>('POST', '/api/onboarding/business', b),
  setLanguage: (language: 'en' | 'hi') => request<{ language: string }>('POST', '/api/me/language', { language }),
  myData: () => request<Record<string, unknown>>('GET', '/api/me/data'),
  erase: () => request<Record<string, unknown>>('POST', '/api/me/erase', {}),
}

/** Who acts: staff when the Risk Officer view is on; otherwise the data principal named in the call (own data). */
function actor(path: string, body: unknown, as?: string): string {
  if (as) return as
  if (path.startsWith('/api/checkout/')) return 'consumer_arjun'  // the Checkout tab always acts as the consumer
  if (currentRole === 'RISK_OFFICER') return STAFF
  const b = (body ?? {}) as Record<string, unknown>
  const inBody = ['merchant_id', 'user_id', 'subject_id'].map((k) => b[k]).find((v) => SUBJECTS.includes(v as never))
  const inPath = SUBJECTS.find((s) => path.includes(`/${s}`) || path.includes(`=${s}`))
  return (inBody as string | undefined) ?? inPath ?? currentMerchant
}

async function request<T>(method: 'GET' | 'POST', path: string, body?: unknown, as?: string): Promise<T> {
  if (session && !demoMode) {
    const res = await fetch(path, {
      method, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${session.token}` },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    if (res.status === 401) { endSession(); onExpired?.() }
    return parse<T>(res)
  }
  const who = actor(path, body, as)
  const send = async () => fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${await tokenFor(who)}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let res = await send()
  if (res.status === 401 && tokens.has(who)) {  // the server restarted with a new per-process key: log in again once
    tokens.delete(who)
    res = await send()
  }
  return parse<T>(res)
}

export const api = {
  personas: () => request<Persona[]>('GET', '/api/personas'),
  consent: (id: SubjectId) => request<ConsentStatus>('GET', `/api/consent/${id}`, undefined, id),
  toggleConsent: (subject_id: SubjectId, action: 'grant' | 'revoke', language: 'en' | 'hi' = 'en') =>  // only the principal's own token may do this
    request<ConsentStatus>('POST', '/api/consent/toggle', { subject_id, action, notice_version: 'v1.0', language, channel: 'app' }, subject_id),

  analyze: (id: MerchantId) => request<Analysis>('GET', `/api/merchant/${id}/analyze`),
  flexSim: (merchant_id: MerchantId, flex_pct: number, principal?: number, apr_pct?: number) =>
    request<FlexSim>('POST', '/api/flex-edi/simulate', { merchant_id, flex_pct, ...(principal ? { principal } : {}), ...(apr_pct ? { apr_pct } : {}) }),
  flexCollections: (merchant_id: MerchantId) =>
    request<CollectionsRun>('POST', '/api/flex-edi/collections/run', { merchant_id }),
  kfs: (id: MerchantId, lender: LenderId, flex_pct: number | null, lang: 'en' | 'hi' = 'en', amount?: number, product: 'flex' | 'bridge' = 'flex') =>
    request<Kfs>('GET', `/api/kfs/${id}/${lender}?lang=${lang}&product=${product}${flex_pct !== null ? `&flex_pct=${flex_pct}` : ''}${amount ? `&amount=${amount}` : ''}`),
  acceptKfs: (merchant_id: MerchantId, lender_id: LenderId, flex_pct: number | null, cooling_off_acknowledged: boolean, kfs_sha256: string, amount_inr?: number, product: 'flex' | 'bridge' = 'flex') =>
    request<KfsAcceptResult>('POST', '/api/kfs/accept', {
      merchant_id, lender_id, cooling_off_acknowledged, kfs_sha256, product,
      ...(flex_pct !== null ? { flex_pct } : {}), ...(amount_inr ? { amount_inr } : {}),
    }),
  checkoutPreapproved: () => request<CheckoutPreapproved>('GET', '/api/checkout/preapproved?user_id=consumer_arjun'),
  checkout: (merchant_category: CheckoutCategory, checkout_amount: number, n_instalments = 3) =>
    request<CheckoutResult>('POST', '/api/checkout/evaluate', { user_id: 'consumer_arjun', merchant_category, checkout_amount, n_instalments }),
  checkoutAccept: (merchant_category: CheckoutCategory, checkout_amount: number, n_instalments: number, kfs_acknowledged: boolean,
    idempotency_key: string, kfs_sha256: string) =>
    request<CheckoutAcceptResult>('POST', '/api/checkout/accept',
      { user_id: 'consumer_arjun', merchant_category, checkout_amount, n_instalments, kfs_acknowledged, idempotency_key, kfs_sha256 }),
  // demo reset is privileged and maker-checker: officer 1 requests, a different officer 2 approves (both demo logins)
  checkoutReset: async () => {
    const r1 = await request<{ approval_id: number }>('POST', '/api/checkout/reset', { user_id: 'consumer_arjun' }, STAFF)
    return request<{ user_id: string; loans_removed: number }>('POST', '/api/checkout/reset',
      { user_id: 'consumer_arjun', approval_id: r1.approval_id }, STAFF_2)
  },
  economics: (input: EconomicsInput) => request<Economics>('POST', '/api/economics/simulate', input),
  economicsDefaults: () => request<Partial<EconomicsInput> & { source: string }>('GET', '/api/economics/defaults'),
  fraudGraph: (id: MerchantId) => request<FraudGraph>('GET', `/api/risk/fraud-graph?merchant_id=${id}`),
  merchantForecast: (id: MerchantId, opening_cash?: number) =>
    request<{ forecast: Forecast; proactive_offer: ProactiveOffer }>('GET', `/api/merchant/${id}/forecast${opening_cash !== undefined ? `?opening_cash=${opening_cash}` : ''}`),
  nudgeReport: () => request<NudgeReport>('GET', '/api/risk/nudges'),
  ladder: (id: MerchantId) => request<Ladder>('GET', `/api/merchant/${id}/ladder`),
  ladderWhatIf: (id: MerchantId, monthly_sales: number, score: number) =>
    request<Ladder & { label: string }>('GET', `/api/merchant/${id}/ladder/what-if?monthly_sales=${monthly_sales}&score=${score}`),
  ladderPolicy: () => request<LadderPolicy>('GET', '/api/risk/ladder-policy'),
  demoForceReview: (merchant_id: MerchantId, on: boolean) =>
    request<{ force_review: boolean }>('POST', '/api/risk/demo/force-review', { merchant_id, on }),
  reviewQueue: () => request<ReviewQueue>('GET', '/api/risk/review-queue'),
  resolveReview: (id: number, outcome: 'CLEAR' | 'DECLINE', note: string) =>
    request<{ case_id: number; outcome: string }>('POST', `/api/risk/review-queue/${id}/resolve`, { outcome, note }),
  auditCheckpoint: () => request<{ rows: number; head_hash: string; storage: string }>('POST', '/api/risk/audit/checkpoint'),
  auditVerify: () => request<{ valid: boolean; anchored: boolean; storage: string; checkpoint: { rows: number; at: string } | null }>('GET', '/api/risk/audit/verify'),
  auditLogs: () => request<AuditResponse>('GET', '/api/risk/audit-logs?limit=60'),
}

export const inr = (n: number, digits = 0) =>
  '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits })
export const inrShort = (n: number) =>
  n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} Cr` : n >= 1e5 ? `₹${(n / 1e5).toFixed(2)}L` : n >= 1e3 ? `₹${(n / 1e3).toFixed(1)}K` : `₹${Math.round(n)}`
export const pct = (n: number, d = 0) => `${(n * 100).toFixed(d)}%`
