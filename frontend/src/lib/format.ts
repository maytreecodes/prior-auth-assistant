// Plain-language labels for codes the API returns. Wording follows the PRD: a PA request is sent
// before treatment; the UI never calls it a claim.
import type { CaseStatus, ConfidenceLevel, CriterionStatus } from "@/api/types";

export const STATUS_LABEL: Record<CaseStatus, string> = {
  NEW: "New",
  CHECKING: "Checking",
  NO_PA_REQUIRED: "No PA needed",
  READY_FOR_REVIEW: "Ready for review",
  NEEDS_DOCS: "Needs documents",
  NOT_MET: "Criteria not met",
  NEEDS_HUMAN_REVIEW: "Needs human review",
  SUBMITTED: "Handed off to CoverMyMeds",
  APPROVED: "Approved by insurer",
  DENIED: "Denied by insurer",
  PENDED: "Pended by insurer",
  DRIFT_DETECTED: "Drift: new authorization needed",
};

export type Tone = "neutral" | "info" | "success" | "warning" | "danger";

export const STATUS_TONE: Record<CaseStatus, Tone> = {
  NEW: "info",
  CHECKING: "info",
  NO_PA_REQUIRED: "neutral",
  READY_FOR_REVIEW: "success",
  NEEDS_DOCS: "warning",
  NOT_MET: "danger",
  NEEDS_HUMAN_REVIEW: "warning",
  SUBMITTED: "info",
  APPROVED: "success",
  DENIED: "danger",
  PENDED: "warning",
  DRIFT_DETECTED: "danger",
};

/** Plain verdict words for a criterion card (Task 21). For an exclusion, "met" means the
 * exclusion applies to the patient (it blocks coverage), so its words and colours are inverted. */
const VERDICT: Record<CriterionStatus, [string, Tone]> = {
  met: ["Meets the rule", "success"],
  met_fda_stand_in: ["Meets: check NCCN", "warning"],
  not_met: ["Doesn't meet", "danger"],
  missing_evidence: ["Information missing", "warning"],
  unknown: ["A person needs to check", "neutral"],
};

const EXCLUSION_VERDICT: Partial<Record<CriterionStatus, [string, Tone]>> = {
  met: ["Rules this out", "danger"],
  not_met: ["Doesn't apply", "success"],
};

export function criterionVerdict(kind: string, status: CriterionStatus): { label: string; tone: Tone } {
  const [label, tone] = (kind === "exclusion" && EXCLUSION_VERDICT[status]) || VERDICT[status];
  return { label, tone };
}

/** A drug's outcome is a case status (plus "NO_PA_REQUIRED"); show it in the same words. */
export function outcomeLabel(outcome: string): string {
  return outcome in STATUS_LABEL ? STATUS_LABEL[outcome as CaseStatus] : outcome.replace(/_/g, " ").toLowerCase();
}

// Display names, as in config/payers.yaml (known gap: not served by the API yet). Cigna isn't
// supported there; a synthetic patient has it, to test an unsupported insurer.
const PAYERS: Record<string, string> = {
  aetna: "Aetna",
  uhc: "UnitedHealthcare",
  cms: "Medicare (CMS)",
  cigna: "Cigna",
};
export const payerName = (id: string | null) => (id ? (PAYERS[id] ?? id) : "—");

const RECIPIENTS: Record<string, string> = {
  outside_lab: "Outside lab",
  referring_provider: "Referring provider",
  internal_staff: "Internal staff",
  coordinator: "PA coordinator",
  care_team: "Care team",
};
export const recipientName = (id: string) => RECIPIENTS[id] ?? id.replace(/_/g, " ");

export function confidenceText(level: ConfidenceLevel | null, score: number | null): string | null {
  if (!level) return null;
  const name = level[0]!.toUpperCase() + level.slice(1);
  return score === null ? name : `${name} · ${Math.round(score * 100)}%`;
}

export function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** A code in words: "refused_unreviewed" → "refused unreviewed". */
export const inWords = (code: string) => code.replace(/_/g, " ");

/** A Simulate EHR order scenario in words (Task 24 AC13): "demo-1" → "Demo case 1",
 * "g14-uhc-mvasi" → "Test case G14", "spare-1" → "Spare patient 1", else the ID without dashes. */
export function scenarioName(id: string): string {
  const demo = /^demo-(\d+)$/.exec(id);
  if (demo) return `Demo case ${demo[1]}`;
  const golden = /^g(\d+)-/.exec(id);
  if (golden) return `Test case G${golden[1]}`;
  const spare = /^spare-(\d+)$/.exec(id);
  if (spare) return `Spare patient ${spare[1]}`;
  return id.replace(/-/g, " ");
}

/** The short case reference people can quote (Task 24): the ID without "case-", in upper case. */
export const caseRef = (id: string) => id.replace(/^case-/, "").toUpperCase();

const ROLES: Record<string, string> = { target: "main drug", backbone: "regimen partner" };
export const roleLabel = (role: string) => ROLES[role] ?? inWords(role);

const STEPS: Record<string, string> = {
  load_chart: "Read the chart",
  eligibility: "Checked insurance",
  split_regimen: "Split the order into drugs",
  pa_requirements: "Checked which drugs need PA",
  evaluate_criteria: "Checked the policy rules",
  conflict_check: "Checked for test results that disagree",
  policy_version_check: "Found the policy changed since its rules were reviewed",
  drift_check: "Checked the regimen change against the approval",
  draft_doc_request: "Drafted a document request",
  draft_care_team_note: "Drafted a care-team note",
};
export const stepLabel = (node: string) => STEPS[node] ?? inWords(node);

const ACTIONS: Record<string, string> = {
  approve_handoff: "approved the hand-off",
  send_message: "sent a message",
  nccn_confirmed: "confirmed a use in NCCN",
  resubmit: "resubmitted to the insurer",
  docs_received: "marked the documents received",
  resolve_review: "resolved the review",
  simulate_decision: "recorded the insurer's decision (simulated)",
};
export const actionLabel = (action: string) => ACTIONS[action] ?? inWords(action);

const OUTBOX_KINDS: Record<string, string> = {
  document_request: "Document request",
  care_team_note: "Care-team note",
};
export const outboxKindLabel = (kind: string) => OUTBOX_KINDS[kind] ?? inWords(kind);

const POLICY_EXCEPTION = /^policy exception may apply: "(.*)"$/;
const CONFLICT = /^conflicting (.+) results in the chart$/;

/** Why a result isn't verified, in plain words; the raw note goes in a tooltip. These match the
 * backend's verification notes (backend/app/domain/citations.py, backend/app/workflow/evaluate.py,
 * backend/app/domain/conflict_override.py, backend/app/domain/attestation.py),
 * so a reworded backend note falls back to "the citation couldn't be checked". */
export function verificationReason(note: string | null): string {
  if (note === "model reported unknown" || note === "the model gave no result")
    return "the assistant couldn't decide this rule from the chart";
  if (note === "parse failure") return "the assistant's answer couldn't be read";
  if (note === "the model couldn't be reached") return "the assistant couldn't reach the AI model";
  const exception = note ? POLICY_EXCEPTION.exec(note) : null;
  if (exception) return `the policy says a person must check this: ${exception[1]}`;
  if (note?.startsWith("criterion text not found in the chunks")) return "the rule's text wasn't found in the policy";
  if (note === "FDA label stand-in doesn't support it") return "the FDA label doesn't support this use";
  const conflict = note ? CONFLICT.exec(note) : null;
  if (conflict) return `the chart has results for ${conflict[1]} that disagree`;
  if (note === "no prescriber attestation found in the chart") return "no statement from the prescriber was found in the chart";
  if (note?.startsWith("quote not found")) return "the quoted chart text wasn't found in the patient's chart";
  if (note?.startsWith("policy quote not found")) return "the quoted policy text wasn't found in the policy";
  return "the citation couldn't be checked";
}
