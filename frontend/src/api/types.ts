// Shapes of the backend responses (design §12). The fixtures in src/test/fixtures are recorded
// from the real API, and backend/tests/integration/test_ui_contract.py fails if they drift apart.

export type CaseStatus =
  | "NEW"
  | "CHECKING"
  | "NO_PA_REQUIRED"
  | "READY_FOR_REVIEW"
  | "NEEDS_DOCS"
  | "NOT_MET"
  | "NEEDS_HUMAN_REVIEW"
  | "SUBMITTED"
  | "APPROVED"
  | "DENIED"
  | "PENDED"
  | "DRIFT_DETECTED";

export type ConfidenceLevel = "high" | "medium" | "low";

export type QueueItem = {
  id: string;
  status: CaseStatus;
  payer: string | null;
  plan_id: string | null;
  /** The registry's name for the plan; null when the plan isn't registered (Task 24). */
  plan_name: string | null;
  confidence_level: ConfidenceLevel | null;
  confidence_score: number | null;
  used_unreviewed_criteria: boolean;
  created_at: string;
  updated_at: string;
  products: string[];
};

export type PaCitation = {
  document_id: string;
  /** The registry's title for the document; null when it has none (Task 24). */
  document_title?: string | null;
  section: string | null;
  page: number | null;
  quote: string | null;
  note: string | null;
};

export type PolicyCitation = {
  document_id: string;
  document_title?: string | null;
  section: string | null;
  page: number | null;
  quote: string | null;
  version: string | null;
  as_of: string | null;
  chunk_id: number | null;
};

export type ChartCitation = { resource: string; path: string; quote: string };

export type CriterionStatus = "met" | "met_fda_stand_in" | "not_met" | "missing_evidence" | "unknown";

export type CriterionResult = {
  id: number;
  criterion_id: string;
  kind: string;
  criterion_text: string;
  status: CriterionStatus;
  verified: boolean;
  structured_evidence: boolean;
  policy_citation: PolicyCitation | null;
  chart_citations: ChartCitation[];
  reasons: string | null;
  verification_note: string | null;
  nccn_confirmed_by: string | null;
  nccn_confirmed_at: string | null;
  /** The reviewer's note on this criterion, shown with the result (not a policy quote). */
  caution: string | null;
  /** Short plain-English rule name from config/criteria-labels.yaml; null when there's none. */
  plain_label: string | null;
};

export type CaseDrug = {
  id: number;
  drug_id: string | null; // the catalog drug ID; null: a code the catalog doesn't support (Tasks 28, 34)
  hcpcs: string;
  product: string;
  role: string;
  pa_required: boolean | null;
  pa_basis: string | null;
  pa_confidence: string | null;
  pa_citation: PaCitation | null;
  bundle: string | null;
  outcome: string | null;
  confidence_level: ConfidenceLevel | null;
  confidence_score: number | null;
  confidence_reasons: string[];
  notes: string[];
  policy_id: string | null;
  unreviewed_criteria: boolean;
  results: CriterionResult[];
};

export type CaseDetail = {
  id: string;
  event_id: string;
  patient_id: string;
  status: CaseStatus;
  payer: string | null;
  plan_id: string | null;
  plan_name: string | null;
  member_id: string | null;
  plan_in_program: boolean | null;
  ordered_on: string | null;
  confidence_level: ConfidenceLevel | null;
  confidence_score: number | null;
  reasons: string[];
  used_unreviewed_criteria: boolean;
  unconfirmed_stand_ins: number;
  created_at: string;
  updated_at: string;
  drugs: CaseDrug[];
  plan_note: string;
};

export type Transition = {
  from_status: CaseStatus | null;
  to_status: CaseStatus;
  actor: string;
  reason: string;
  at: string;
};

export type AgentStep = {
  node: string;
  inputs: Record<string, unknown>;
  output: Record<string, unknown>;
  provider: string | null;
  model: string | null;
  prompt_id: string | null;
  prompt_version: number | null;
  raw_output: string | null;
  validation: string | null;
  confidence: string | null;
  score: number | null;
  latency_ms: number | null;
  retrieved_chunk_ids: number[];
  at: string;
};

export type HumanAction = { actor: string; action: string; details: Record<string, unknown>; at: string };

export type Audit = { transitions: Transition[]; steps: AgentStep[]; human_actions: HumanAction[] };

export type OutboxItem = {
  id: number;
  kind: string;
  recipient: string;
  /** Null for a drift alert: it is about the regimen, not one drug (Task 34). */
  drug_id: string | null;
  /** The codes a drift alert is about; empty for other messages. */
  codes: string[];
  subject: string;
  body: string;
  status: "draft" | "sent";
  generated_by: string;
  sent_by: string | null;
  sent_at: string | null;
  created_at: string;
};

export type LogLine = Record<string, unknown> & { event?: string; level?: string; timestamp?: string };

export type CoverageRow = {
  payer_id: string;
  plan_id: string;
  plan_name: string | null;
  drug_id: string;
  document_id: string;
  /** Null when the registry has no real title for the document (Task 24). */
  title: string | null;
  version: string | null;
  url: string;
  retrieved: string;
  document_status: string;
  criteria_status: string | null;
  reviewed_by: string | null;
  reviewed_on: string | null;
  /** The policy version the rules were reviewed against, and whether it differs from `version` (Task 35). */
  reviewed_version: string | null;
  version_changed: boolean;
};

export type Scenario = {
  id: string;
  title: string;
  /** The first condition on the chart (demo cards). */
  cancer: string | null;
  /** What the demo should show, in plain words; null for non-demo patients. */
  expected_path: string | null;
  patient_id: string;
  payer: string;
  plan: string;
  plan_name: string | null;
  drugs: string[];
  regimen_change: boolean;
  label_is_simulation: boolean;
};

/** A custom-order regimen from config (GET /simulation/regimens), with each code's product name. */
export type Regimen = {
  name: string;
  codes: string[];
  products: { hcpcs: string; name: string }[];
};

export type DemoUser = { id: string; name: string; role: string };

export type Health = { status: string; db: string; demo_allow_unreviewed_criteria: boolean };

export type SimulatedOrder = { case_id: string; duplicate: boolean; event: Record<string, unknown> };

export type ActionResult = { status: string; reference?: string | null };

/** GET /cases/{id}/order (Task 22): the EHR order event the case was opened from. */
export type CaseOrder = {
  event_id: string;
  kind: "order" | "regimen_change";
  patient_id: string;
  ordered_on: string;
  drugs: { hcpcs: string; dose: string | null; product_name: string | null }[];
  replaces_case_id: string | null;
};

/** GET /cases/{id}/packets (Task 25): a packet as sent to CoverMyMeds, newest first. */
export type PacketCitation = {
  document_id?: string;
  document_title?: string | null;
  section?: string | null;
  page?: number | null;
  quote?: string | null;
};
export type PacketCriterion = {
  criterion_id: string;
  status: CriterionStatus;
  verified: boolean;
  policy_citation: PacketCitation | null;
  chart_citations: ChartCitation[];
  /** The rule's kind, looked up on read from its criteria file; absent when the file is gone (Task 34). */
  kind?: string;
};
export type PacketDrug = {
  product: string;
  hcpcs: string;
  dose: string | null;
  pa_required: boolean | null;
  criteria: PacketCriterion[];
};
export type SentPacket = {
  reference: string;
  submitted_by: string;
  submitted_at: string;
  decision: CaseStatus | null;
  decided_at: string | null;
  packet: {
    patient: { member_id: string | null };
    plan: { payer: string | null; plan_id: string | null };
    diagnoses: { icd10: string; display: string }[];
    drugs: PacketDrug[];
    additional_information?: string;
  };
};

/** A FHIR resource as stored: only `resourceType` is guaranteed; the UI reads fields defensively. */
export type FhirResource = { resourceType: string; [key: string]: unknown };

/** GET /cases/{id}/chart (Task 22): the patient's FHIR bundle, as the chart port returned it. */
export type FhirBundle = { resourceType: string; entry?: { resource?: FhirResource }[]; [key: string]: unknown };
