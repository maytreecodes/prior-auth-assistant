// One drug on a case (Task 21): plain answers at a glance, the citations folded under "Show proof".
// Fail-safe warnings (unverified or missing citation) are never folded away.
import { ChevronDown, ChevronRight, FileText, Quote } from "lucide-react";
import { type ReactNode, useId, useState } from "react";
import { useConfirmNccn } from "@/api/queries";
import type { CaseDrug, ChartCitation, CriterionResult, FhirBundle } from "@/api/types";
import { ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { citationLabel } from "@/lib/chart-labels";
import { confidenceText, criterionVerdict, outcomeLabel, roleLabel, verificationReason } from "@/lib/format";

/** A cited document's title, never its internal ID (Task 24). */
const documentTitle = (title: string | null | undefined) => title ?? "Insurer document";

/** A disclosure button; the folded content isn't rendered until it's opened. */
function ShowProof({
  summary,
  children,
}: {
  summary: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const Icon = open ? ChevronDown : ChevronRight;
  return (
    <div className="text-xs">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen(!open)}
        className="inline-flex items-center gap-1 rounded-sm text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <Icon className="size-3" aria-hidden />
        {open ? "Hide proof" : `Show proof: ${summary}`}
      </button>
      {open && (
        <div id={panelId} className="mt-2 space-y-2 border-l-2 pl-3">
          {children}
        </div>
      )}
    </div>
  );
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function SourceLine({ parts }: { parts: (string | null | undefined)[] }) {
  return (
    <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-muted-foreground">
      <FileText className="mt-0.5 size-3" aria-hidden />
      {parts.filter(Boolean).map((part, i) => (
        <span key={i}>{part}</span>
      ))}
    </div>
  );
}

function ChartEvidence({ citations, chart }: { citations: ChartCitation[]; chart: FhirBundle | undefined }) {
  return (
    <div>
      <div className="font-medium">From the patient's chart</div>
      <ul className="mt-1 space-y-1" aria-label="Chart evidence">
        {citations.map((c) => (
          <li key={`${c.resource}-${c.path}`} className="flex gap-2">
            <Quote
              className="mt-0.5 size-3 shrink-0 text-muted-foreground"
              aria-hidden
            />
            <span>
              <span className="font-medium">{c.quote}</span>{" "}
              <span className="text-muted-foreground" title={`${c.resource} · ${c.path}`}>
                · {citationLabel(chart, c)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PaNeeded({ drug }: { drug: CaseDrug }) {
  const answer =
    drug.pa_required === null ? "Unknown" : drug.pa_required ? "Yes" : "No";
  const c = drug.pa_citation;
  return (
    <div className="space-y-2 rounded-md bg-muted/60 p-3 text-sm">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-medium">
          Does this plan need approval for this drug?
        </span>
        <ToneBadge tone={drug.pa_required ? "info" : "neutral"}>
          {answer}
        </ToneBadge>
        {drug.pa_confidence && (
          <Muted className="text-xs">confidence {drug.pa_confidence}</Muted>
        )}
      </div>
      {c ? (
        <ShowProof
          summary={`approval list${c.page !== null ? ` p. ${c.page}` : ""}`}
        >
          {c.note && <div>{c.note}</div>}
          <SourceLine
            parts={[
              documentTitle(c.document_title),
              c.section,
              c.page !== null ? `p. ${c.page}` : null,
            ]}
          />
          {c.quote && (
            <blockquote className="border-l-2 pl-2 text-muted-foreground italic">
              “{c.quote}”
            </blockquote>
          )}
        </ShowProof>
      ) : (
        <Muted className="block text-xs">
          {drug.pa_required === null
            ? "No PA-list citation: treated as unknown, so a person must check."
            : "No PA-list citation recorded for this decision."}
        </Muted>
      )}
    </div>
  );
}

function NccnBox({
  caseId,
  result,
  editable,
}: {
  caseId: string;
  result: CriterionResult;
  editable: boolean;
}) {
  const confirm = useConfirmNccn(caseId);
  const id = `nccn-${result.id}`;
  const done = result.nccn_confirmed_by !== null;
  return (
    <div className="space-y-2 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs">
      <p className="text-amber-900">
        This insurer follows NCCN, a paid cancer-drug guide we can't access
        here, so we checked the drug's FDA-approved uses instead. Please confirm
        in NCCN before approval.
      </p>
      <div className="flex items-center gap-2">
        <Checkbox
          id={id}
          checked={done}
          disabled={done || !editable || confirm.isPending}
          onCheckedChange={(checked) =>
            checked === true && confirm.mutate(result.id)
          }
        />
        <Label htmlFor={id} className="text-xs font-normal">
          I confirmed in NCCN that this use is supported
          {done && ` (by ${result.nccn_confirmed_by})`}
        </Label>
      </div>
      {confirm.error && (
        <ErrorAlert
          title="Couldn't save the NCCN confirmation"
          error={confirm.error}
        />
      )}
    </div>
  );
}

function hasProof(result: CriterionResult): boolean {
  return result.policy_citation !== null || result.chart_citations.length > 0;
}

function proofSummary(result: CriterionResult): string {
  const p = result.policy_citation;
  const n = result.chart_citations.length;
  const policy = p
    ? p.page !== null
      ? `policy p. ${p.page}`
      : "policy"
    : null;
  const chart = n > 0 ? plural(n, "chart item") : null;
  if (policy && !chart) return "policy only";
  return [policy, chart].filter(Boolean).join(", ");
}

function CriterionItem({
  caseId,
  result,
  editable,
  chart,
}: {
  caseId: string;
  result: CriterionResult;
  editable: boolean;
  chart: FhirBundle | undefined;
}) {
  const p = result.policy_citation;
  const verdict = criterionVerdict(result.kind, result.status);
  const quoteDiffers =
    p?.quote && !result.criterion_text.startsWith(p.quote.replace(/…$/, ""));
  return (
    <li
      aria-label={`${result.criterion_id} ${verdict.label}`}
      className="space-y-2 py-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <ToneBadge tone={verdict.tone}>{verdict.label}</ToneBadge>
        {result.kind === "exclusion" && (
          <ToneBadge tone="neutral">not-covered rule</ToneBadge>
        )}
        {result.kind === "product" && (
          <ToneBadge tone="neutral">preferred-version rule</ToneBadge>
        )}
        {!result.verified && (
          <ToneBadge tone="danger">citation not verified</ToneBadge>
        )}
        {!result.verified && result.verification_note && (
          <span className="text-xs text-muted-foreground" title={result.verification_note}>
            Why not verified: {verificationReason(result.verification_note)}
          </span>
        )}
      </div>
      <p className="text-sm font-medium">
        {result.plain_label ?? result.criterion_text}
      </p>
      {result.reasons && (
        <p className="text-sm text-muted-foreground">Why: {result.reasons}</p>
      )}
      {/* An exclusion or preferred-version rule that doesn't apply may pass with no citation. */}
      {!p && result.status !== "not_met" && (
        <Muted className="block text-xs">
          No policy citation, so this can't count as met.
        </Muted>
      )}
      {result.caution && (
        <p className="rounded-sm border-l-2 border-amber-500 bg-amber-50 px-2 py-1 text-xs dark:bg-amber-950/40">
          <span className="font-medium">Reviewer's note: </span>
          {result.caution}
        </p>
      )}
      {result.status === "met_fda_stand_in" && (
        <NccnBox caseId={caseId} result={result} editable={editable} />
      )}
      {hasProof(result) && (
        <ShowProof summary={proofSummary(result)}>
          {p && (
            <div className="space-y-1">
              <div className="font-medium">The rule, in the policy's words</div>
              {result.plain_label && <p>{result.criterion_text}</p>}
              {quoteDiffers && (
                <blockquote className="border-l-2 pl-2 text-muted-foreground italic">
                  “{p.quote}”
                </blockquote>
              )}
              <SourceLine
                parts={[
                  documentTitle(p.document_title),
                  p.section,
                  p.page !== null ? `p. ${p.page}` : null,
                  p.version,
                  p.as_of && `as of ${p.as_of}`,
                ]}
              />
            </div>
          )}
          {result.chart_citations.length > 0 && (
            <ChartEvidence citations={result.chart_citations} chart={chart} />
          )}
          {result.verified &&
            result.verification_note &&
            result.verification_note !== "verified" && (
              <Muted className="block text-xs">
                Check: {result.verification_note}
              </Muted>
            )}
        </ShowProof>
      )}
    </li>
  );
}

export function DrugSection({
  caseId,
  drug,
  editable,
  chart,
}: {
  caseId: string;
  drug: CaseDrug;
  editable: boolean;
  /** The patient's chart, for plain citation labels; undefined while it loads or if it failed. */
  chart?: FhirBundle;
}) {
  const headingId = `drug-${drug.id}`;
  const confidence = confidenceText(
    drug.confidence_level,
    drug.confidence_score,
  );
  return (
    <Card role="region" aria-labelledby={headingId} className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle
          id={headingId}
          className="flex flex-wrap items-baseline gap-2 text-base"
        >
          {drug.product}
          <span className="text-xs font-normal text-muted-foreground">
            {roleLabel(drug.role)}
          </span>
          <span className="font-mono text-xs font-normal text-muted-foreground">
            billing code {drug.hcpcs}
          </span>
        </CardTitle>
        <div className="flex flex-wrap gap-2 text-xs">
          {drug.outcome && (
            <ToneBadge tone="neutral">{outcomeLabel(drug.outcome)}</ToneBadge>
          )}
          {confidence && (
            <ToneBadge tone="neutral">confidence {confidence}</ToneBadge>
          )}
          {drug.unreviewed_criteria && (
            <ToneBadge
              tone="danger"
              className="border-red-600 bg-red-600 text-white"
            >
              Unreviewed criteria
            </ToneBadge>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 px-4">
        <PaNeeded drug={drug} />
        {drug.confidence_reasons.length > 0 && (
          <Muted className="block text-xs">
            Why this confidence: {drug.confidence_reasons.join("; ")}
          </Muted>
        )}
        {drug.notes.map((n, i) => (
          <Muted key={`${i}-${n}`} className="block text-xs">
            {n}
          </Muted>
        ))}
        {drug.results.length > 0 && (
          <div>
            <h3 className="text-sm font-semibold">
              The insurer's rules for this drug
            </h3>
            <ul className="divide-y">
              {drug.results.map((r) => (
                <CriterionItem
                  key={r.id}
                  caseId={caseId}
                  result={r}
                  editable={editable}
                  chart={chart}
                />
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
