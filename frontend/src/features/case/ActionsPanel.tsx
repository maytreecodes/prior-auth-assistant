// What a person can do with the case in its current state. The backend enforces every rule
// again (the UI only explains why a button is off).
import { CheckCircle2, Send } from "lucide-react";
import { useState } from "react";
import {
  useApproveHandoff,
  useAudit,
  useDocsReceived,
  useRegimenChange,
  useResolve,
  useResubmit,
  useScenarios,
  useSimulateDecision,
} from "@/api/queries";
import type { CaseDetail, CriterionResult } from "@/api/types";
import { ErrorAlert, Muted, SimulationButton } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { criterionVerdict } from "@/lib/format";
import { href } from "@/lib/route";
import { useUserName } from "@/lib/user-name";

export function unconfirmedStandIns(c: CaseDetail): number {
  return c.drugs.flatMap((d) => d.results).filter((r) => r.status === "met_fda_stand_in" && !r.nccn_confirmed_by).length;
}

const MET = new Set(["met", "met_fda_stand_in"]);
const NAME_LIMIT = 80;

/** A rule's plain name, or its policy text cut to 80 characters (Task 24: never its ID). */
function ruleName(r: CriterionResult): string {
  const name = r.plain_label ?? r.criterion_text;
  return name.length <= NAME_LIMIT ? name : `${name.slice(0, NAME_LIMIT - 1).trimEnd()}…`;
}

function resultProblem(r: CriterionResult): string | null {
  if (!r.verified) return `${ruleName(r)}: citation not verified`;
  const passes = r.kind === "exclusion" ? r.status === "not_met" : MET.has(r.status);
  return passes ? null : `${ruleName(r)}: ${criterionVerdict(r.kind, r.status).label}`;
}

/** Why the case can't be handed off yet. Mirrors the backend guard (packet.handoff_problems and
 * the state machine), so the button explains itself; the backend still enforces every rule. */
export function handoffBlockers(c: CaseDetail): string[] {
  const blockers: string[] = [];
  const needing = c.drugs.filter((d) => d.pa_required && d.outcome !== null);
  if (needing.length === 0) blockers.push("No drug on this case needs PA, or none was evaluated.");
  for (const d of needing) {
    if (d.results.length === 0) blockers.push(`${d.product}: no verified criteria results.`);
    for (const r of d.results) {
      const problem = resultProblem(r);
      if (problem) blockers.push(`${d.product}: ${problem}.`);
    }
  }
  if (c.used_unreviewed_criteria) {
    blockers.push("Uses unreviewed criteria (demo only), so it can't be handed off for submission.");
  }
  const n = unconfirmedStandIns(c);
  if (n === 1) blockers.push("1 FDA-label stand-in needs its NCCN check.");
  if (n > 1) blockers.push(`${n} FDA-label stand-ins need their NCCN check.`);
  return blockers;
}

function Handoff({ c }: { c: CaseDetail }) {
  const approve = useApproveHandoff(c.id);
  const blockers = handoffBlockers(c);
  return (
    <div className="space-y-3">
      <Muted className="block">
        Approving sends this PA request, with its cited evidence, to CoverMyMeds (simulated here). A person always approves.
      </Muted>
      {blockers.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm text-amber-900">
          {blockers.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      )}
      <Button disabled={blockers.length > 0 || approve.isPending} onClick={() => approve.mutate()}>
        <Send aria-hidden /> Approve and hand off to CoverMyMeds
      </Button>
      {approve.data && (
        <p className="flex items-center gap-2 text-sm text-emerald-800">
          <CheckCircle2 className="size-4" aria-hidden /> Handed off. CoverMyMeds reference {approve.data.reference}
        </p>
      )}
      {approve.error && <ErrorAlert title="Hand-off refused" error={approve.error} />}
    </div>
  );
}

/** The CoverMyMeds reference, from the audit trail's hand-off action (it outlives the click). */
function HandoffReference({ caseId }: { caseId: string }) {
  const audit = useAudit(caseId);
  const userName = useUserName();
  // The latest submission: the first hand-off, or a resubmission after the insurer pended it.
  const handoff = audit.data?.human_actions
    .filter((a) => a.action === "approve_handoff" || a.action === "resubmit")
    .at(-1);
  const reference = handoff?.details["reference"];
  if (typeof reference !== "string") return null;
  const verb = handoff?.action === "resubmit" ? "Resubmitted" : "Handed off";
  return (
    <p className="flex items-center gap-2 text-sm text-emerald-800">
      <CheckCircle2 className="size-4" aria-hidden /> {verb} by {userName(handoff?.actor)}. CoverMyMeds reference {reference}
    </p>
  );
}

function InsurerDecision({ c }: { c: CaseDetail }) {
  const decide = useSimulateDecision(c.id);
  return (
    <div className="space-y-3">
      <HandoffReference caseId={c.id} />
      <Muted className="block">
        The PA request is with the insurer. In production the decision arrives from CoverMyMeds; here you simulate it.
      </Muted>
      <div className="flex flex-wrap gap-2">
        <SimulationButton size="sm" disabled={decide.isPending} onClick={() => decide.mutate("APPROVED")}>
          Insurer approves
        </SimulationButton>
        <SimulationButton size="sm" disabled={decide.isPending} onClick={() => decide.mutate("DENIED")}>
          Insurer denies
        </SimulationButton>
        <SimulationButton size="sm" disabled={decide.isPending} onClick={() => decide.mutate("PENDED")}>
          Insurer pends (asks for more)
        </SimulationButton>
      </div>
      {decide.error && <ErrorAlert title="Couldn't record the decision" error={decide.error} />}
    </div>
  );
}

function DocsReceived({ c }: { c: CaseDetail }) {
  const received = useDocsReceived(c.id);
  return (
    <div className="space-y-3">
      <Muted className="block">Send the document request in the Outbox. When the documents arrive, re-check the case.</Muted>
      <Button variant="outline" disabled={received.isPending} onClick={() => received.mutate()}>
        Documents received: re-check
      </Button>
      {received.error && <ErrorAlert title="Couldn't re-check" error={received.error} />}
    </div>
  );
}

const RESOLUTIONS = [
  { to: "CHECKING", label: "Re-check the case" },
  { to: "READY_FOR_REVIEW", label: "Ready for review" },
  { to: "NOT_MET", label: "Criteria not met" },
] as const;

function Resolve({ c }: { c: CaseDetail }) {
  const resolve = useResolve(c.id);
  const [to, setTo] = useState<(typeof RESOLUTIONS)[number]["to"]>("CHECKING");
  const [reason, setReason] = useState("");
  return (
    <div className="space-y-3">
      <Muted className="block">The assistant wasn't sure. Decide the next step and say why; it goes in the audit trail.</Muted>
      <div className="space-y-1">
        <Label htmlFor="resolve-to">Next step</Label>
        <Select value={to} onValueChange={(v) => setTo(v as typeof to)}>
          <SelectTrigger id="resolve-to" className="w-60">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {RESOLUTIONS.map((r) => (
              <SelectItem key={r.to} value={r.to}>
                {r.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-1">
        <Label htmlFor="resolve-reason">Reason</Label>
        <Textarea id="resolve-reason" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
      </div>
      <Button disabled={!reason.trim() || resolve.isPending} onClick={() => resolve.mutate({ to, reason: reason.trim() })}>
        Resolve
      </Button>
      {resolve.error && <ErrorAlert title="Couldn't resolve" error={resolve.error} />}
    </div>
  );
}

function Resubmit({ c }: { c: CaseDetail }) {
  const resubmit = useResubmit(c.id);
  const [information, setInformation] = useState("");
  return (
    <div className="space-y-3">
      <HandoffReference caseId={c.id} />
      <Muted className="block">
        The insurer paused the request and asked for more information. Add it here and resubmit; the same checks as the
        first hand-off apply.
      </Muted>
      <div className="space-y-1">
        <Label htmlFor="resubmit-information">Information for the insurer</Label>
        <Textarea
          id="resubmit-information"
          value={information}
          required
          maxLength={2000}
          onChange={(e) => setInformation(e.target.value)}
        />
      </div>
      <Button
        disabled={!information.trim() || resubmit.isPending}
        onClick={() => resubmit.mutate(information.trim())}
      >
        <Send aria-hidden /> Resubmit to CoverMyMeds
      </Button>
      {resubmit.data?.reference && <p className="text-sm">Resubmitted. Reference {resubmit.data.reference}.</p>}
      {resubmit.error && <ErrorAlert title="Couldn't resubmit" error={resubmit.error} />}
    </div>
  );
}

function RegimenChange({ c }: { c: CaseDetail }) {
  const scenarios = useScenarios();
  const change = useRegimenChange();
  const preset = scenarios.data?.find((s) => s.patient_id === c.patient_id && s.regimen_change)?.id;
  return (
    <div className="space-y-3">
      <Muted className="block">
        The insurer approved this regimen. If the oncologist changes it, the assistant checks whether the approval still covers it
        (authorization drift).
      </Muted>
      <SimulationButton
        size="sm"
        disabled={!preset || change.isPending}
        onClick={() => preset && change.mutate({ case_id: c.id, preset })}
      >
        Simulate regimen change
      </SimulationButton>
      {!preset && scenarios.data && <Muted className="block text-xs">No prepared regimen change for this patient.</Muted>}
      {change.data && (
        <p className="text-sm">
          Regimen change sent.{" "}
          <a className="text-primary underline" href={href.case(change.data.case_id)}>
            Open the new case
          </a>
        </p>
      )}
      {change.error && <ErrorAlert title="Couldn't send the regimen change" error={change.error} />}
    </div>
  );
}

const NOTES: Partial<Record<CaseDetail["status"], string>> = {
  NEW: "Waiting for the background service to start checking this case.",
  CHECKING: "The assistant is checking the chart and the policy.",
  NO_PA_REQUIRED: "No drug on this order needs PA under this plan. Nothing to send.",
  NOT_MET: "The criteria aren't met. A note for the care team, with alternatives, is in the Outbox.",
  DENIED: "The insurer denied the PA request. Consider a peer-to-peer review or an appeal.",
  DRIFT_DETECTED:
    "The regimen changed after approval and the approval no longer covers it. The new regimen has its own case in the queue.",
};

export function ActionsPanel({ c }: { c: CaseDetail }) {
  let body;
  if (c.status === "READY_FOR_REVIEW") body = <Handoff c={c} />;
  else if (c.status === "SUBMITTED") body = <InsurerDecision c={c} />;
  else if (c.status === "PENDED") body = <Resubmit c={c} />;
  else if (c.status === "NEEDS_DOCS") body = <DocsReceived c={c} />;
  else if (c.status === "NEEDS_HUMAN_REVIEW") body = <Resolve c={c} />;
  else if (c.status === "APPROVED") body = <RegimenChange c={c} />;
  else body = <Muted className="block">{NOTES[c.status] ?? "No action needed."}</Muted>;
  return (
    <Card className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle className="text-base">Next step</CardTitle>
      </CardHeader>
      <CardContent className="px-4">{body}</CardContent>
    </Card>
  );
}
