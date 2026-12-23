/** Static UI constants for BillOS. */

export const SUGGESTIONS = [
  'What contracts exist for the selected client(s), and which are scanned or handwritten?',
  'List the extracted fee line items and their catalog codes with page citations.',
  'Compare active contracted fees against sample ERP invoices — what might be missing?',
  'Summarize the CPI escalation terms and termination clauses.',
]

export const FRONTEND_AGENTS: { key: string; display: string; metricKey: string; blurb: string }[] = [
  { key: 'contract_hierarchy', display: 'Hierarchy Agent', metricKey: 'hierarchy', blurb: 'Document types, dates, parties, styles, and parent-child amendment tree' },
  { key: 'contract_scope', display: 'Engagement Overview Agent', metricKey: 'engagement_overview', blurb: 'Per-contract addresses, signatories, document type, style, and executive summary' },
  { key: 'product_module', display: 'Product Module Agent', metricKey: 'product_module', blurb: 'Products, schedules, and modules within each contract' },
  { key: 'fee_digitization', display: 'Fee Description Agent', metricKey: 'extraction', blurb: 'Every fee line item with price, checkbox state, page, and section header' },
  { key: 'material_match', display: 'Material Code Matching Agent', metricKey: 'material_match', blurb: 'Standardized catalog code matched to each billable line item' },
  { key: 'material_validation', display: 'Invoice Validated Material Agent', metricKey: 'material_validation', blurb: 'Re-scores matched codes against sample ERP invoice history with confidence bands' },
  { key: 'cpi_terms', display: 'CPI Terms Agent', metricKey: 'cpi', blurb: 'Annual escalation terms — eligibility dates, caps, and notice requirements' },
  { key: 'termination_clause', display: 'Termination Clause Agent', metricKey: 'termination', blurb: 'For-cause vs. for-convenience termination, notice periods, and early-termination fees' },
  { key: 'mnr_template', display: 'Billing Setup Template Agent', metricKey: 'mnr_template', blurb: 'Color-coded ERP-ready billing setup draft exported to Excel' },
]

export const AGENT_DISPLAY: Record<string, string> = Object.fromEntries(
  FRONTEND_AGENTS.map((a) => [a.key, a.display]),
)
