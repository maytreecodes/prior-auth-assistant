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

// Display names, as in config/payers.yaml (known gap: not served by the API yet).
const PAYERS: Record<string, string> = { aetna: "Aetna", uhc: "UnitedHealthcare", cms: "Medicare (CMS)" };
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
