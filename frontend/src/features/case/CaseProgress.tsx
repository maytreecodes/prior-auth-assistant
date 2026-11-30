// What the assistant is doing, and for how long, while a case is New or Checking (Task 17).
// Built from data the UI already reads: the case's updated_at and the audit trail's steps, which
// the worker saves as each one finishes. Both the timer and the step filter treat updated_at as the
// start of the run. That holds because the backend changes it only on a status change
// (case_store.insert_transition) and at the end of a run (case_store.save_run). If anything ever
// touches it mid-run, the timer resets and finished steps disappear: look there first.
import { AlertTriangle, Check, Circle, Clock, Loader2 } from "lucide-react";
import { useAudit } from "@/api/queries";
import type { AgentStep, CaseDetail } from "@/api/types";
import { SLOW_AFTER_MS, STUCK_AFTER_MS } from "@/config";
import { STATUS_LABEL } from "@/lib/format";
import { formatElapsed, parseTime, useElapsed } from "@/lib/elapsed";

type StepState = "done" | "current" | "to do";

const STEPS: { label: string; matches: (node: string) => boolean }[] = [
  { label: "Read the chart", matches: (n) => n === "load_chart" },
  { label: "Check insurance", matches: (n) => n === "eligibility" },
  { label: "Split the order into drugs", matches: (n) => n === "split_regimen" },
  { label: "Check which drugs need PA", matches: (n) => n === "pa_requirements" },
  { label: "Check the policy rules with the AI model", matches: (n) => n === "evaluate_criteria" },
  { label: "Draft requests or notes", matches: (n) => n.startsWith("draft_") },
];
/** One evaluate_criteria step is saved per drug, so the AI step stays current until a later step. */
const AI_STEP = 4;

/** Each step's state, from the steps saved since this run started (`since`, or all if unknown). */
export function stepStates(steps: AgentStep[], since: number | null): StepState[] {
  const furthest = steps
    .filter((s) => since === null || (parseTime(s.at) ?? -Infinity) >= since)
    .map((s) => STEPS.findIndex((step) => step.matches(s.node)))
    .reduce((max, i) => Math.max(max, i), -1);
  const current = furthest === AI_STEP ? AI_STEP : furthest + 1;
  return STEPS.map((_, i) => (i < current ? "done" : i === current ? "current" : "to do"));
}

const ICON = {
  done: <Check className="size-4 text-emerald-600" aria-hidden />,
  current: <Loader2 className="size-4 animate-spin text-sky-600" aria-hidden />,
  "to do": <Circle className="size-4 text-muted-foreground/50" aria-hidden />,
};
const SPOKEN = { done: "(done)", current: "(in progress)", "to do": "(to do)" };

function StepList({ states }: { states: StepState[] }) {
  return (
    <ol className="space-y-1.5">
      {STEPS.map((step, i) => {
        const state = states[i]!;
        return (
          <li
            key={step.label}
            aria-current={state === "current" ? "step" : undefined}
            className={`flex items-center gap-2 ${state === "to do" ? "text-muted-foreground" : ""} ${state === "current" ? "font-medium" : ""}`}
          >
            {ICON[state]}
            {step.label}
            <span className="sr-only">{SPOKEN[state]}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** "3 minutes" for whole minutes, otherwise m:ss, so the text stays true if the threshold changes. */
function durationText(ms: number): string {
  if (ms % 60_000 !== 0) return formatElapsed(ms);
  const minutes = ms / 60_000;
  return `${minutes} minute${minutes === 1 ? "" : "s"}`;
}
const STUCK_AFTER_TEXT = durationText(STUCK_AFTER_MS);

function Notice({ elapsed, status }: { elapsed: number; status: CaseDetail["status"] }) {
  if (elapsed > STUCK_AFTER_MS) {
    return (
      <p role="status" className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
        <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
        <span>
          {status === "NEW" ? "Still waiting for the worker" : "Still checking"} after more than {STUCK_AFTER_TEXT}, so
          it may be stuck. Check that the worker is running (<code>uv run python -m app.worker</code> in{" "}
          <code>backend/</code>).
        </span>
      </p>
    );
  }
  if (elapsed > SLOW_AFTER_MS) {
    return (
      <p role="note" className="flex items-start gap-2 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sky-900">
        <Clock className="mt-0.5 size-4 shrink-0" aria-hidden />
        <span>
          Taking longer than usual. The free model can take 1–3 minutes on a long policy. This page updates by itself, so
          you can leave it and come back.
        </span>
      </p>
    );
  }
  return null;
}

export function CaseProgress({ c }: { c: CaseDetail }) {
  const audit = useAudit(c.id, { poll: true });
  const elapsed = useElapsed(c.updated_at);
  return (
    <section aria-label="Progress" className="space-y-3 rounded-lg border bg-card p-4 text-sm">
      <div className="flex items-center gap-2 font-medium">
        <Loader2 className="size-4 animate-spin" aria-hidden />
        {c.status === "CHECKING" ? "Checking the chart and the policy" : STATUS_LABEL[c.status]}
        {elapsed !== null && (
          <span className="font-normal tabular-nums text-muted-foreground">· {formatElapsed(elapsed)} elapsed</span>
        )}
      </div>
      {c.status === "NEW" && <p className="text-muted-foreground">Waiting for the worker to pick this case up.</p>}
      {audit.data && <StepList states={stepStates(audit.data.steps, parseTime(c.updated_at))} />}
      {elapsed !== null && <Notice elapsed={elapsed} status={c.status} />}
    </section>
  );
}
