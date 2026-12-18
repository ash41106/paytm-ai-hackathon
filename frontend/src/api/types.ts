export type Role = 'MERCHANT' | 'RISK_OFFICER'
export type MerchantId = 'kirana_ramesh' | 'electronics_priya' | 'fraud_vikram'
export type SubjectId = MerchantId | 'consumer_arjun'
export type LenderId = 'hero_fincorp' | 'aditya_birla' | 'smfg_india'

export interface Persona {
  id: SubjectId
  type: 'merchant' | 'consumer'
  name: string
  business: string | null
  city: string
  category: string
  upi: string
  mobile: string
  pan_masked: string
  soundbox_id: string | null
  tagline: string
  wallet_balance?: number
}

export interface ConsentStatus {
  subject_id: SubjectId
  active: boolean
  status: 'GRANTED' | 'REVOKED' | 'NONE'
  consent_hash: string | null
  purpose_code: string
  purpose: string
  granted_at: string | null
  expires_at: string | null
  hash_verified: boolean | null
}

export interface Features {
  monthly_gmv: number
  gmv_90d: number
  txn_count_90d: number
  unique_payers: number
  active_days: number
  active_days_ratio: number
  /** share of transactions made by payers who paid 2+ times (model input) */
  repeat_sales_share: number
  /** share of distinct payers who came back at least once */
  repeat_customer_share: number
  avg_ticket_size: number
  ticket_cv: number
  /** week-to-week overlap of the hour-of-day sales pattern (0-1) */
  trading_hours_consistency: number
  cashflow_volatility_index: number
}

export interface FraudSummary {
  reciprocity_ratio: number
  return_flow_ratio: number
  round_amount_ratio: number
  payer_concentration_index: number
  scc_count: number
  cycle_count: number
  loop_volume_inr: number
  circular_fraud_score: number
  is_fraud_flagged: boolean
  loop_proof: string[]
  evidence: string[]
}

export interface GraphNode { id: string; label: string; role: 'merchant' | 'colluder' | 'supplier' | 'customer'; volume: number; is_suspicious: boolean }
export interface GraphEdge { source: string; target: string; amount: number; count: number; round_ratio: number; is_suspicious: boolean }
export interface FraudGraph extends FraudSummary { graph: { nodes: GraphNode[]; edges: GraphEdge[] } }

export interface ReasonCode { feature: string; points: number; value: number | null; label: string; text: string }
export interface Scorecard {
  score: number
  base_score: number
  probability_of_default: number
  reason_codes: ReasonCode[]
  /** merchant-facing rows: integrity signals merged into one 'Clean transaction pattern' row; same sum */
  merchant_reason_codes: ReasonCode[]
  /** expected default rate at the floor of each limit band (cut-off calibrated to a 12% PD) */
  pd_bands: { band: string; min_score: number; limit_share_pct: number; pd_at_floor_pct: number | null }[]
  model_version: string
  train_auc: number
  explainer: string
}

export interface Counterfactual {
  feature: string
  action: string
  score_delta: number
  new_score: number
  limit_delta_inr: number
  apr_delta_pct: number
  horizon_days: number
  reaches_cutoff: boolean
  multi_step: boolean
  text: string
}

export interface Offer {
  lender_id: LenderId
  lender_name: string
  highlight: string
  eligible: boolean
  min_score: number
  principal: number
  apr_pct: number
  processing_fee_pct: number
  processing_fee_inr: number
  total_interest_inr: number
  tenure_days: number
  disbursal_tat: string
  ineligible_reason: string | null
}

export interface Forecast {
  history: { date: string; actual: number }[]
  forecast: { date: string; forecast: number; lower: number; upper: number }[]
  baseline_daily: number
  crunch_detected: boolean
  crunch_gap_inr: number
  crunch_start: string
  crunch_end: string
  crunch_in_days: number
  message: string
  method: string
}

export interface FlexDay {
  day: number
  settlement: number
  fixed_deduction: number
  fixed_bounce: boolean
  fixed_bounce_marker: number | null
  flex_deduction: number
  flex_shortfall: boolean
  fixed_outstanding: number
  flex_outstanding: number
  fixed_retained: number
  flex_retained: number
}

export interface FlexSim {
  inputs: { principal: number; apr_pct: number; tenure_days: number; flex_pct: number; floor: number; cap: number }
  total_repayable: number
  /** merchant-calibrated Flex % whose expected tenure is near the stated tenure */
  default_flex_pct: number
  tenure: { stated_days: number; expected_days: number; max_days: number; expected_interest_inr: number; expected_total_repayable: number; note: string }
  fixed_edi: number
  avg_flex_deduction: number
  daily: FlexDay[]
  hypothetical: boolean
  summary: {
    fixed_bounces: number
    flex_bounces: number
    bounce_charge_inr: number
    penalties_saved_inr: number
    credit_score_hit_avoided_pts: number
    fixed_paid_30d: number
    flex_paid_30d: number
    fixed_days_to_repay: number
    flex_days_to_repay: number | null
    days_to_repay_diff: number | null
    fixed_stress_days: number
    flex_stress_days: number
    merchant_survival_uplift_pct: number
  }
}

export type Decision = 'AUTO_APPROVED' | 'APPROVED_FLEX_EDI' | 'REJECTED_FRAUD' | 'DECLINED_SCORE'
  | 'DECLINED_THIN_FILE' | 'DECLINED_LOW_GMV'

export interface Analysis {
  decision_id: string
  merchant: Persona & { pan: string }
  consent: { hash: string; purpose_code: string; expires_at: string }
  features: Features
  fraud: FraudSummary
  scorecard: Scorecard
  decision: Decision
  approved_limit: number
  /** null unless approved */
  base_apr_pct: number | null
  rejection: { title: string; summary: string; evidence: string[]; appeal: string } | null
  counterfactuals: Counterfactual[]
  offers: Offer[]
  forecast: Forecast
  flex_edi: FlexSim
  latency_ms: number
}

export interface Kfs {
  kfs_id: string
  generated_on: string
  regulatory_basis: string
  lender: { name: string; registration: string; type: string }
  lsp: { name: string; role: string }
  borrower: { name: string; business: string | null; upi: string }
  loan: {
    type: string
    principal_inr: number
    nominal_interest_rate_pct: number
    annual_percentage_rate_pct: number
    tenure_days: number
    expected_tenure_days: number
    max_tenure_days: number
    tenure_note: string
    processing_fee_inr: number
    processing_fee_note: string
    total_interest_inr: number
    total_amount_payable_inr: number
    net_disbursed_inr: number
  }
  repayment: { mode: string; flex_edi_pct: number; daily_floor_inr: number; daily_cap_inr: number; no_sales_day: string; prepayment: string }
  charges: { penal_charges: string; other_charges: string }
  cooling_off: { period_days: number; text: string }
  disbursal: { direct_bank_to_bank: boolean; text: string }
  grievance_redressal: {
    nodal_officer_lender: { name: string; email: string; phone: string }
    nodal_officer_lsp: { name: string; email: string; phone: string }
    escalation: string
  }
  data_privacy: string
  first_due_date: string
}

export interface KfsAcceptResult { status: string; decision_id: string; kfs_id: string; message: string; cooling_off_ends: string }

export type CheckoutCategory = 'Electricity Bill' | 'Flight Booking' | 'Hospital'
export interface CheckoutInstallment { n: number; due: string; amount: number; note: string }
export interface CheckoutOffer {
  product: string
  n_instalments: number
  lender: string
  bill_amount_inr: number
  upfront_today_inr: number
  credit_amount_inr: number
  processing_fee_inr: number
  interest_inr: number
  apr_pct: number
  total_payable_inr: number
  total_cost_of_credit_inr: number
  monthly_emi_inr: number
  headline: string
  installments: CheckoutInstallment[]
  cash_flows: { date: string; amount: number }[]
  kfs_summary: Record<string, string | number>
}
export interface CheckoutCheck {
  id: 'salary_stability' | 'bill_discipline' | 'category_line' | 'exposure_cap' | 'foir'
  check: string
  pass: boolean
  value: number
  threshold: number
  reason: string
  hard: boolean
}
export interface CheckoutExposure {
  open_loans: number
  outstanding_principal_inr: number
  existing_monthly_emi_inr: number
  upfront_paid_inr: number
}
export interface CheckoutCounterOffer {
  type: 'LONGER_SPLIT' | 'SMALLER_AMOUNT'
  n_instalments: number
  offer: CheckoutOffer | null
  max_credit_inr?: number
  message: string
}
export interface CheckoutResult {
  user_id: string
  merchant_category: CheckoutCategory
  category_priority: string
  checkout_amount: number
  available_balance: number
  shortfall_inr: number
  approved: boolean
  decision: 'APPROVED' | 'DECLINED' | 'NOT_NEEDED'
  moment: { user_segment: string; trigger: string; shortfall_inr: number; pre_approved_line_inr: number; line_available_inr: number }
  exposure: CheckoutExposure & { credit_line_inr: number; line_available_inr: number }
  checks: CheckoutCheck[]
  reasons: string[]
  signals: {
    avg_monthly_salary: number
    salary_credits_90d: number
    salary_day: number
    avg_monthly_spend: number
    monthly_disposable: number
    existing_monthly_emi: number
    inflow_stability_index: number
    affordability_ratio: number
    bill_pay_on_time_ratio: number
  } | Record<string, never>
  offer: CheckoutOffer | null
  counter_offer: CheckoutCounterOffer | null
  max_eligible_inr: number
  message: string | null
  model_version: string
  latency_ms: number
}
export interface CheckoutPreapproved {
  user_id: string
  segment: string
  name: string
  available_balance: number
  pre_approved: boolean
  credit_line_inr: number
  line_available_inr: number
  exposure: CheckoutExposure
  next_salary_date: string
  avg_monthly_salary: number
  bill_pay_on_time_ratio: number
  open_loans: { loan_id: string; merchant_category: string; principal_inr: number; monthly_emi_inr: number; n_instalments: number; cooling_off_ends: string; created_at: string }[]
  latency_ms: number
}
export interface CheckoutAcceptResult {
  status: 'SANCTIONED'
  loan_id: string
  decision_id: string
  idempotent_replay: boolean
  credit_amount_inr: number
  upfront_today_inr: number
  fee_inr: number
  apr_pct: number
  schedule: CheckoutInstallment[]
  cooling_off_ends: string
  message: string
}

export interface EconomicsInput {
  active_soundbox_merchants: number
  eligible_pct: number
  offer_conversion_pct: number
  avg_loan_ticket_inr: number
  flex_edi_npa_reduction_bps: number
  fraud_graph_prevention_pct: number
}

export interface Economics {
  kpis: {
    annual_net_revenue_cr: number
    origination_fee_cr: number
    servicing_fee_cr: number
    npa_loss_prevented_cr: number
    fraud_loss_prevented_cr: number
    partner_value_cr: number
    take_rate_upside_cr: number
    retention_ltv_uplift_cr: number
    retention_annual_cr: number
    scoring_cost_cr: number
    cac_inr: number
    disbursed_cr: number
    borrowers: number
    eligible_merchants: number
    npa_pulse_pct: number
    revenue_per_borrower_inr: number
  }
  comparison: { metric: string; traditional: number; pulsecredit: number }[]
  waterfall: { name: string; value: number }[]
  assumptions: Record<string, string | number>
}

export interface AuditRow {
  id: number
  decision_id: string
  event_type: string
  subject: string
  model_version: string | null
  score: number | null
  decision: string | null
  reason_codes: string[]
  consent_hash: string | null
  details: Record<string, unknown>
  created_at: string
  prev_hash: string
  row_hash: string
}

export interface AuditResponse {
  chain: { valid: boolean; broken_at_id: number | null; rows: number; head_hash?: string }
  logs: AuditRow[]
  consents: { id: number; subject_id: string; purpose_code: string; status: string; consent_hash: string; created_at: string; expires_at: string | null }[]
}
