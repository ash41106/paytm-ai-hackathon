export type Role = 'MERCHANT' | 'RISK_OFFICER'
/** demo personas ('kirana_ramesh' …) or a signed-up merchant ('m_…') */
export type MerchantId = string
export type SubjectId = string
export type LenderId = 'hero_fincorp' | 'aditya_birla' | 'smfg_india'

export interface Persona {
  id: SubjectId
  type: 'merchant' | 'consumer'
  name: string
  business: string | null
  city: string
  category: string
  /** pseudonymous token; raw UPI / mobile / PAN are never in the persona directory (F7) */
  subject_token: string
  upi_masked?: string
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
  model_version: string
  refunds_excluded_inr: number
  decision: 'CLEAR' | 'REFER' | 'BLOCK'
  refer_for_review: boolean
  reciprocity_by_window: Record<string, number>
  signals: Record<string, boolean>
  reason_codes: { code: string; text: string }[]
  data_scope: string
  governance: { config_version: string; refer_at: number; block_at: number; block_min_signals: number; note: string }
  compute: { ego_nodes: number; cycles_enumerated: number; truncated: boolean; ms: number }
  loop_proof: string[]
  evidence: string[]
}

export interface GraphNode { id: string; label: string; role: 'merchant' | 'loop_counterparty' | 'supplier' | 'customer'; volume: number; is_suspicious: boolean }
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
  holdout_auc: number
  auc_label: string
  pd_calibrated: number
  pd_calibration_mult: number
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
  /** computed over the eligible offers: Lowest all-in APR / Lowest total cost / Fastest disbursal */
  badges: string[]
  eligible: boolean
  min_score: number
  principal: number
  apr_pct: number
  processing_fee_pct: number
  processing_fee_inr: number
  list_apr_pct: number
  rate_reduced_for_apr_cap: boolean
  /** highest Flex % that keeps the all-in APR within 36% with this lender (the slider is limited to it) */
  max_flex_pct: number | null
  total_interest_inr: number
  all_in_apr_pct: number | null
  total_cost_inr: number | null
  tenure_days: number
  disbursal_tat: string
  disbursal_rank: number
  counter_offer: { amount_inr: number; text: string } | null
  ineligible_reason: string | null
}

export interface Forecast {
  history: { date: string; actual: number }[]
  forecast: { date: string; forecast: number; lower: number; upper: number; p20: number; festival: string | null }[]
  cold_start: boolean
  baseline_daily: number
  crunch_detected: boolean
  crunch_gap_inr: number
  gap_point_inr?: number
  gap_p20_inr?: number
  crunch_start: string | null
  crunch_end: string | null
  crunch_in_days: number | null
  committed_outflows: { date: string; payee_masked: string; amount: number; cadence: string }[]
  festivals_in_horizon: string[]
  festival_uplift?: number
  cash_model: {
    opening_cash_inr: number; opening_cash_source: 'merchant_entered' | 'proxy_net_upi_7d'; opening_cash_proxy_inr: number
    min_buffer_inr: number; balance_path: number[]; balance_path_expected: number[]; note: string
  } | null
  backtest: { origins: number; horizon_days?: number; wape_pct: number | null; q10: number; q20: number; q90: number; coverage_p10_p90_pct: number | null } | null
  message: string
  method: string
}

export interface ProactiveOffer {
  show_offer: boolean
  suppressed_reasons: string[]
  /** the Bridge: never returned without a lender; withheld (null + NO_COMPLIANT_PRICING) if no lender can price it */
  offer: {
    product_code: 'BRIDGE'; lender_id: LenderId; lender_name: string; amount_inr: number; upper_amount_inr: number
    flex_pct: number; apr_pct: number; all_in_apr_pct: number; processing_fee_inr: number; tenure_days: number; repay_by: string
    interest_if_held_to_end_inr: number; total_if_held_to_end_inr: number; upper_interest_if_held_to_end_inr: number
    product: string; headline: string; repayment: string; fee_note: string
    default_option: 'expected' | 'slow_only'
    expected_repaid_in_window_inr: number | null; expected_total_days_if_not_prepaid: number | null; rolls_into_flex_inr: number | null
  } | null
  delivery: {
    scheduled_at: string; quiet_hours_ist: string; quiet_hours_now: boolean; channels: string[]
    in_app_text: string; soundbox_voice_hi: string | null; opt_out: string; frequency_cap: string
  } | null
  min_lead_days: number
}

export interface FlexDay {
  day: number
  settlement: number
  fixed_deduction: number
  fixed_bounce: boolean
  fixed_bounce_marker: number | null
  flex_deduction: number
  flex_shortfall: boolean
  /** carried-forward floor shortfall after this day (no penalty; caught up on good days) */
  flex_carried_forward: number
  fixed_outstanding: number
  flex_outstanding: number
  fixed_retained: number
  flex_retained: number
}

export interface CostSide {
  principal: number
  interest: number
  expected_bounce_charges: number
  expected_bounces: number
  total: number
  days_to_repay: number
}

export interface CostComparison {
  basis: string
  fixed: CostSide & { repaid_in_horizon: boolean }
  flex: CostSide & { hits_max_tenure: boolean }
  flex_saves_inr: number
  interest_difference_inr: number
  bounce_charges_avoided_inr: number
  sensitivity_bank_buffer: { buffer_inr: number; fixed_bounces: number; fixed_days_to_repay: number; fixed_total: number; flex_saves_inr: number; text: string }
  headline: string
}

export interface Scenario { scenario: string; days: number; interest_inr: number; total_inr: number; apr_all_in_pct?: number }
export interface ScheduleWeek { week: number; days: string; expected_deduction_inr: number; balance_after_inr: number; note?: string }
export interface FlexRisk {
  out_of_sample: { train_days: string; test_days: string; flex_pct: number; predicted_days: number; realised_days: number; error_days: number; realised_hits_max: boolean } | null
  expected_loss: { paths: number; block_days: number; p_residual_at_max: number; mean_residual_inr: number; lgd_assumed: number; expected_loss_inr: number; expected_loss_pct_of_principal: number }
}
export interface DataHygiene { txns_in: number; duplicates_removed: number; dedupe_key: string | null; refunds_netted_inr: number; outage_days_excluded: number; history_days: number; thin_history: boolean }

export interface MaxTenure {
  max_days: number
  hits_max_tenure: boolean
  residual_inr: number
  conversion_days: number
  conversion_edi_inr: number
  conversion_interest_inr: number
}

export interface CharterItem { id: string; title: string; detail: string; proof: string; verified: boolean }

export interface FlexSim {
  inputs: { principal: number; apr_pct: number; tenure_days: number; flex_pct: number; floor: number; cap: number }
  /** Flex amount repayable (= tenure.expected_total_repayable = cost_comparison.flex.total) */
  total_repayable: number
  fixed_total_repayable: number
  /** merchant-calibrated default: the largest % whose expected tenure is >= the stated tenure (avg/day <= fixed EDI) */
  default_flex_pct: number
  calibration_rule: 'avg_le_edi' | 'fast_payer' | 'max_share'
  max_share_pct: number
  hits_max_tenure: boolean
  max_tenure: MaxTenure
  tenure: {
    stated_days: number; expected_days: number; flex_phase_days: number; max_days: number
    expected_interest_inr: number; expected_total_repayable: number; hits_max_tenure: boolean; note: string
  }
  cost_comparison: CostComparison
  fixed_edi: number
  /** flex total / expected days, like-for-like with the fixed EDI */
  avg_flex_deduction: number
  avg_flex_deduction_30d: number
  vs_fixed: { avg_flex_per_day: number; fixed_edi: number; diff_per_day: number; flex_avg_le_edi: boolean; total_saving_inr: number; text: string }
  backtest: { window_days: number; label: string; fixed_model_note: string }
  daily: FlexDay[]
  trust_charter: CharterItem[]
  calibration: { flex_pct: number; rule: string; haircut: number; stressed_days: number; stressed_hits_max: boolean; thin_history: boolean }
  risk: FlexRisk
  scenarios: Scenario[]
  schedule: ScheduleWeek[]
  data_hygiene: DataHygiene
  hypothetical: boolean
  summary: {
    fixed_bounces: number
    flex_bounces: number
    flex_subfloor_days: number
    flex_carried_forward_inr: number
    flex_carry_outstanding_inr: number
    bounce_charge_inr: number
    penalties_saved_inr: number
    credit_score_hit_avoided_pts: number
    fixed_paid_30d: number
    flex_paid_30d: number
    fixed_days_to_repay: number
    flex_days_to_repay: number
    days_to_repay_diff: number
    fixed_stress_days: number
    flex_stress_days: number
    stress_days_avoided: number
    stress_days_avoided_pct: number
    stress_need_inr: number
    stress_day_definition: string
  }
}

export type Decision = 'AUTO_APPROVED' | 'APPROVED_FLEX_EDI' | 'APPROVED_STARTER' | 'REJECTED_FRAUD' | 'PENDING_REVIEW' | 'DECLINED_BUREAU' | 'DECLINED_KYC' | 'DECLINED_SCORE'
  | 'DECLINED_THIN_FILE' | 'DECLINED_LOW_GMV'

export interface Analysis {
  decision_id: string
  /** the owner sees its own profile; staff see masked identifiers */
  merchant: Persona & { pan: string; upi: string; mobile: string }
  consent: { hash: string; purpose_code: string; expires_at: string }
  features: Features
  fraud: FraudSummary
  scorecard: Scorecard
  decision: Decision
  /** "Eligible with partner NBFCs (indicative)": the lender's own decision at KFS acceptance is final */
  decision_basis: string | null
  data_sources: string[]
  approved_limit: number
  /** null unless approved */
  base_apr_pct: number | null
  rejection: { title: string; summary: string; evidence: string[]; appeal: string } | null
  counterfactuals: Counterfactual[]
  offers: Offer[]
  forecast: Forecast
  flex_edi: FlexSim
  proactive_offer: ProactiveOffer
  priced_lender_id: LenderId | null
  active_sanction: KfsAcceptResult | null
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
    apr_cap_note: string
    rate_note: string | null
    tenure_days: number
    expected_tenure_days: number
    max_tenure_days: number
    tenure_note: string
    hits_max_tenure: boolean
    max_tenure_conversion: MaxTenure
    processing_fee_inr: number
    processing_fee_note: string
    total_interest_inr: number
    total_amount_payable_inr: number
    cost_vs_fixed_edi: CostComparison
    scenarios: Scenario[]
    scenario_note: string
    net_disbursed_inr: number
  }
  repayment: {
    mode: string; flex_edi_pct: number; carry_trigger_inr: number; daily_cap_inr: number; no_sales_day: string
    carry_forward_clause: string; settlement_basis: string; backup_mandate: string
    max_share_of_daily_sales_pct: number; slow_day_rule: string; avg_daily_deduction_inr: number
    fixed_edi_equivalent_inr: number; prepayment: string
  }
  charges: { penal_charges: string; other_charges: string }
  cooling_off: { period_days: number; starts_on: string; ends_on: string; first_deduction_on: string; text: string }
  recovery: { agents: string; conduct: string }
  privacy_policy: { lender: string; lsp: string; note: string }
  kfs_sha256: string
  kfs_version: string
  lang: 'en' | 'hi'
  labels: Record<string, string>
  translations: Record<string, string>
  disbursal: { direct_bank_to_bank: boolean; text: string }
  grievance_redressal: {
    nodal_officer_lender: { name: string; email: string; phone: string }
    nodal_officer_lsp: { name: string; email: string; phone: string }
    escalation: string
  }
  trust_charter: CharterItem[]
  repayment_schedule_annex: { basis: string; weeks: ScheduleWeek[] }
  data_privacy: string
  first_due_date: string
}

export interface SanctionLetter {
  sanction_id: string; issued_by: string; on_behalf_via: string; kfs_id: string; kfs_sha256: string; principal_inr: number
  nominal_rate_pct: number; all_in_apr_pct: number; expected_total_payable_inr: number; flex_edi_pct: number
  cooling_off_ends: string; first_deduction_on: string; status: string; terms: string
}
export interface KfsAcceptResult {
  status: string; decision_id?: string; sanction_id: string; kfs_id: string; kfs_sha256: string; lender_name: string
  message: string; cooling_off_ends: string; first_deduction_on: string; idempotent_replay: boolean; sanction_letter: SanctionLetter
}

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
  kfs_sha256: string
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
  mandate?: { type: string; status: string; max_debit_inr: number; debit_dates: string[] }
  cic_reporting?: string
  kfs_sha256?: string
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
  scenario: 'bear' | 'base' | 'bull'
  active_soundbox_merchants: number
  eligible_pct: number
  offer_conversion_pct: number
  avg_loan_ticket_inr: number
  tenure_days: number
  repeat_pct: number
  apr_pct: number
  lender_fee_pct: number
  fee_share_pct: number
  interest_share_pct: number
  collection_fee_pct: number
  bridge_share_pct: number
  dlg_pct: number
  lgd_pct: number
  pd_multiplier: number
  flex_loss_reduction_pct: number
  cost_to_serve_inr: number
  fraud_graph_prevention_pct: number
}

export interface Economics {
  scenario: string
  per_loan: {
    ticket_inr: number; tenure_days: number; borrower_interest_inr: number; borrower_processing_fee_inr: number
    all_in_apr_pct: number; within_apr_cap: boolean; paytm_fee_share_inr: number; paytm_interest_share_inr: number
    paytm_collection_fee_inr: number; bridge_fee_forgone_inr: number; dlg_payout_inr: number; cost_to_serve_inr: number
    cost_to_serve_breakdown: Record<string, number>; net_inr: number; net_margin_bps_of_ticket: number
    scoring_allocated_inr: number; net_definition: string
    pd_annual_pct: number; pd_per_loan_pct: number; expected_loss_rate_pct: number; annual_credit_cost_pct: number; pd_multiplier: number
  }
  annual: {
    eligible_merchants: number; borrowers: number; loans: number; cycles_per_borrower: number; disbursed_cr: number
    revenue_cr: number; dlg_payout_cr: number; cost_to_serve_cr: number; scoring_cost_cr: number; net_cr: number
    dlg_deposit_cash_cr: number; dlg_topup_cash_cr: number; dlg_cash_note: string
    pool_losses_cr: number; lender_bears_cr: number; paytm_share_of_losses_pct: number
  }
  views: Record<'model_scorecard' | 'cfo_plan', { annual_net_cr: number; net_per_loan_inr: number; loss_rate_pct: number; annual_credit_cost_pct: number; pd_multiplier: number }>
  break_even_pd_multiplier: number | null
  levers_to_profit_cfo_plan: { lever: string; current: number; break_even_value: number | null }[]
  pd_calibration_note: string
  waterfall: { name: string; value: number }[]
  break_even: { loss_rate_pct: number | null; current_loss_rate_pct: number; headroom_x: number | null; note: string }
  scenarios: Record<'bear' | 'base' | 'bull', { annual_net_cr: number; net_per_loan_inr: number; loss_rate_pct: number; annual_credit_cost_pct: number; pd_multiplier: number; flex_loss_reduction_pct: number }>
  tornado: { lever: string; low_cr: number; high_cr: number; swing_cr: number }[]
  losses: { band_mix: Record<string, number>; band_pd_annual_pct: Record<string, number>; lgd_pct: number; flex_loss_reduction_pct: number; flex_source: string }
  who_pays: string[]
  illustrative: { label: string; partner_fraud_loss_avoided_cr: number; fraud_assumption: string; soundbox_retention_note: string }
  assumptions: Record<string, unknown>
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

export interface CollectionsRun {
  merchant_id: string; flex_pct: number; batches: number
  ledger: { inserted: number; duplicates_ignored: number }
  rows: { collection_id: string; batch_date: string; sales_dates: string; net_settlement_inr: number; deduction_inr: number; carried_forward_inr: number; outstanding_inr: number }[]
  events: { type: string; batch_date: string; text: string }[]
  diversion_alerts: { type: string; as_of: string; last_7d_inr: number; baseline_7d_inr: number; drop_pct: number; active_days_of_7: number; action: string }[]
  diversion_alert_days: number; outstanding_inr: number; data_hygiene: DataHygiene; modelled: string
}

export interface ReviewCase {
  id: number; merchant_id: string; subject: string; model_version: string; score: number; reason_codes: string[]
  status: 'OPEN' | 'CLEARED' | 'BLOCKED'; created_at: string; due_at: string; age_hours: number; sla_breached: boolean
  outcome: 'CLEAR' | 'DECLINE' | null; note: string | null; reviewer: string | null; resolved_at: string | null
}
export interface ReviewStats { referrals: number; merchants_decided: number; referral_rate_pct: number | null; resolved: number; open: number; cleared_pct: number | null; median_hours_to_resolve: number | null; definition: string }
export interface ReviewQueue { sla_working_days: number; stats: ReviewStats; open: number; sla_breached_open: number; cases: ReviewCase[] }

export interface NudgeReport {
  nudges: { id: number; merchant_id: string; crunch_start: string; send_on: string; channels: string; amount_inr: number; taken_up: number | null; crunch_happened: number | null }[]
  sent: number; take_up_rate: number | null; crunch_precision: number | null; judged: number; definition: string
}

export interface LadderCriterion { id: string; label: string; current: number; target: number; met: boolean; progress_pct: number }
export interface LadderRung { rung: number; name: string; amount_inr: number; band_floor: number | null; criteria: LadderCriterion[]; all_met: boolean; capped_by: string[]; uplift: boolean }
export interface Ladder {
  eligible: boolean; reason?: string; status?: 'ACTIVE' | 'PAUSED' | 'DOWNGRADED'; status_reasons?: string[]
  basis?: { avg90_monthly_inr: number; runrate30_monthly_inr: number; conservative_basis_inr: number; seasonal_merchant: boolean; growth_note: string }
  on_time_streak_weeks?: number; weeks?: { from: string; to: string; due_inr: number; collected_inr: number; progress_pct: number; sales_inr: number; on_time: boolean }[]
  current: { rung: number; name: string; amount_inr: number } | null; next: LadderRung | null
  rungs: LadderRung[]; headline?: string | null; rules?: { pause: string; downgrade: string; caps: string }
  signals?: { gmv_growth_pct: number; soundbox_active_last_30: number; repayment_source: string }
}
export interface LadderPolicy { rungs: { rung: number; name: string; score_band: string; on_time_weeks: number; soundbox_active_min_of_30: number; gmv_growth_min_pct: number | null; growth_note: string | null }[] }

export interface Account {
  user_id: string; name: string; mobile_masked: string; language: 'en' | 'hi'; onboarded: boolean
  business: { business: string; category_key: string; category: string; city: string; sales_band: string; soundbox_id: string | null } | null
}
export interface Session { access_token: string; expires_in: number; merchant_id: string; account: Account }
