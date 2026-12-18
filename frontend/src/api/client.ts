import type {
  Analysis, AuditResponse, CheckoutAcceptResult, CheckoutCategory, CheckoutPreapproved, CheckoutResult, ConsentStatus, Economics, EconomicsInput,
  CollectionsRun, FlexSim, Forecast, NudgeReport, ProactiveOffer, ReviewQueue, FraudGraph, Kfs, KfsAcceptResult, LenderId, MerchantId, Persona, Role, SubjectId,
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
export const setRole = (r: Role) => { currentRole = r }

async function request<T>(method: 'GET' | 'POST', path: string, body?: unknown, role?: Role): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Role': role ?? currentRole },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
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

export const api = {
  personas: () => request<Persona[]>('GET', '/api/personas'),
  consent: (id: SubjectId) => request<ConsentStatus>('GET', `/api/consent/${id}`),
  toggleConsent: (subject_id: SubjectId, action: 'grant' | 'revoke') =>
    request<ConsentStatus>('POST', '/api/consent/toggle', { subject_id, action }),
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
  checkoutAccept: (merchant_category: CheckoutCategory, checkout_amount: number, n_instalments: number, kfs_acknowledged: boolean, idempotency_key: string) =>
    request<CheckoutAcceptResult>('POST', '/api/checkout/accept',
      { user_id: 'consumer_arjun', merchant_category, checkout_amount, n_instalments, kfs_acknowledged, idempotency_key }),
  // demo reset is a privileged action: sent as RISK_OFFICER (the backend also allows it in PULSE_DEMO_MODE with consent)
  checkoutReset: () => request<{ user_id: string; loans_removed: number }>('POST', '/api/checkout/reset', { user_id: 'consumer_arjun' }, 'RISK_OFFICER'),
  economics: (input: EconomicsInput) => request<Economics>('POST', '/api/economics/simulate', input),
  fraudGraph: (id: MerchantId) => request<FraudGraph>('GET', `/api/risk/fraud-graph?merchant_id=${id}`),
  merchantForecast: (id: MerchantId, opening_cash?: number) =>
    request<{ forecast: Forecast; proactive_offer: ProactiveOffer }>('GET', `/api/merchant/${id}/forecast${opening_cash !== undefined ? `?opening_cash=${opening_cash}` : ''}`),
  nudgeReport: () => request<NudgeReport>('GET', '/api/risk/nudges'),
  reviewQueue: () => request<ReviewQueue>('GET', '/api/risk/review-queue'),
  resolveReview: (id: number, outcome: 'CLEAR' | 'DECLINE', note: string) =>
    request<{ case_id: number; outcome: string }>('POST', `/api/risk/review-queue/${id}/resolve`, { outcome, note }),
  auditLogs: () => request<AuditResponse>('GET', '/api/risk/audit-logs?limit=60'),
}

export const inr = (n: number, digits = 0) =>
  '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits })
export const inrShort = (n: number) =>
  n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} Cr` : n >= 1e5 ? `₹${(n / 1e5).toFixed(2)}L` : n >= 1e3 ? `₹${(n / 1e3).toFixed(1)}K` : `₹${Math.round(n)}`
export const pct = (n: number, d = 0) => `${(n * 100).toFixed(d)}%`
