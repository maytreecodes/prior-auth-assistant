// One drug on a case: "PA needed?" with the PA-list citation, then the criteria checklist.
import { FileText, Quote } from "lucide-react";
import { useConfirmNccn } from "@/api/queries";
import type { CaseDrug, CriterionResult } from "@/api/types";
import { ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { CRITERION_LABEL, CRITERION_TONE, confidenceText, outcomeLabel } from "@/lib/format";

function PaNeeded({ drug }: { drug: CaseDrug }) {
  const answer = drug.pa_required === null ? "Unknown" : drug.pa_required ? "Yes" : "No";
  const c = drug.pa_citation;
  return (
    <div className="rounded-md bg-muted/60 p-3 text-sm">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-medium">PA needed?</span>
        <ToneBadge tone={drug.pa_required ? "info" : "neutral"}>{answer}</ToneBadge>
        {drug.pa_confidence && <Muted className="text-xs">confidence {drug.pa_confidence}</Muted>}
      </div>
      {c ? (
        <div className="mt-2 space-y-1 text-xs">
          {c.note && <div>{c.note}</div>}
          <div className="flex flex-wrap gap-x-2 text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <FileText className="size-3" aria-hidden />
              {c.document_id}
            </span>
            {c.section && <span>{c.section}</span>}
            {c.page !== null && <span>p. {c.page}</span>}
          </div>
          {c.quote && <blockquote className="border-l-2 pl-2 text-muted-foreground italic">“{c.quote}”</blockquote>}
        </div>
      ) : (
        <Muted className="mt-1 block text-xs">
          {drug.pa_required === null
            ? "No PA-list citation: treated as unknown, so a person must check."
            : "No PA-list citation recorded for this decision."}
        </Muted>
      )}
    </div>
  );
}

function NccnBox({ caseId, result, editable }: { caseId: string; result: CriterionResult; editable: boolean }) {
  const confirm = useConfirmNccn(caseId);
  const id = `nccn-${result.id}`;
  const done = result.nccn_confirmed_by !== null;
  return (
    <div className="mt-2 space-y-2 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs">
      <p className="text-amber-900">
        This plan's policy defers to the NCCN Compendium (a licensed guideline we can't use here), so the FDA label stands in.
        Check NCCN yourself before approval.
      </p>
      <div className="flex items-center gap-2">
        <Checkbox
          id={id}
          checked={done}
          disabled={done || !editable || confirm.isPending}
          onCheckedChange={(checked) => checked === true && confirm.mutate(result.id)}
        />
        <Label htmlFor={id} className="text-xs font-normal">
          I confirmed in NCCN that this use is supported
          {done && ` (by ${result.nccn_confirmed_by})`}
        </Label>
      </div>
      {confirm.error && <ErrorAlert title="Couldn't save the NCCN confirmation" error={confirm.error} />}
    </div>
  );
}

function CriterionItem({ caseId, result, editable }: { caseId: string; result: CriterionResult; editable: boolean }) {
  const p = result.policy_citation;
  const quoteDiffers = p?.quote && !result.criterion_text.startsWith(p.quote.replace(/…$/, ""));
  return (
    <li aria-label={`${result.criterion_id} ${CRITERION_LABEL[result.status]}`} className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <ToneBadge tone={CRITERION_TONE[result.status]}>{CRITERION_LABEL[result.status]}</ToneBadge>
        <span className="font-mono text-xs text-muted-foreground">{result.criterion_id}</span>
        {result.kind !== "criterion" && <ToneBadge tone="neutral">{result.kind.replace(/_/g, " ")}</ToneBadge>}
        {!result.verified && <ToneBadge tone="danger">citation not verified</ToneBadge>}
      </div>
      <p className="text-sm">{result.criterion_text}</p>
      {p ? (
        <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <FileText className="size-3" aria-hidden />
            {p.document_id}
          </span>
          {p.section && <span>{p.section}</span>}
          {p.page !== null && <span>p. {p.page}</span>}
          {p.version && <span>{p.version}</span>}
          {p.as_of && <span>as of {p.as_of}</span>}
        </div>
      ) : (
        <Muted className="text-xs">No policy citation, so this can't count as met.</Muted>
      )}
      {quoteDiffers && <blockquote className="border-l-2 pl-2 text-xs text-muted-foreground italic">“{p?.quote}”</blockquote>}
      {result.chart_citations.length > 0 && (
        <ul className="space-y-1" aria-label="Chart evidence">
          {result.chart_citations.map((c) => (
            <li key={`${c.resource}-${c.path}`} className="flex gap-2 text-xs">
              <Quote className="mt-0.5 size-3 shrink-0 text-muted-foreground" aria-hidden />
              <span>
                <span className="font-medium">{c.quote}</span>{" "}
                <span className="text-muted-foreground">
                  · {c.resource} · {c.path}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {result.verification_note && result.verification_note !== "verified" && (
        <Muted className="block text-xs">Check: {result.verification_note}</Muted>
      )}
      {result.caution && (
        <p className="rounded-sm border-l-2 border-amber-500 bg-amber-50 px-2 py-1 text-xs dark:bg-amber-950/40">
          <span className="font-medium">Reviewer's note: </span>
          {result.caution}
        </p>
      )}
      {result.status === "met_fda_stand_in" && <NccnBox caseId={caseId} result={result} editable={editable} />}
    </li>
  );
}

export function DrugSection({ caseId, drug, editable }: { caseId: string; drug: CaseDrug; editable: boolean }) {
  const headingId = `drug-${drug.id}`;
  const confidence = confidenceText(drug.confidence_level, drug.confidence_score);
  return (
    <Card role="region" aria-labelledby={headingId} className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle id={headingId} className="flex flex-wrap items-baseline gap-2 text-base">
          {drug.product}
          <span className="font-mono text-xs font-normal text-muted-foreground">{drug.hcpcs}</span>
          <span className="text-xs font-normal text-muted-foreground">{drug.role}</span>
        </CardTitle>
        <div className="flex flex-wrap gap-2 text-xs">
          {drug.outcome && <ToneBadge tone="neutral">{outcomeLabel(drug.outcome)}</ToneBadge>}
          {confidence && <ToneBadge tone="neutral">confidence {confidence}</ToneBadge>}
          {drug.unreviewed_criteria && (
            <ToneBadge tone="danger" className="border-red-600 bg-red-600 text-white">
              Unreviewed criteria
            </ToneBadge>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 px-4">
        <PaNeeded drug={drug} />
        {drug.confidence_reasons.length > 0 && (
          <Muted className="block text-xs">Why this confidence: {drug.confidence_reasons.join("; ")}</Muted>
        )}
        {drug.notes.map((n, i) => (
          <Muted key={`${i}-${n}`} className="block text-xs">
            {n}
          </Muted>
        ))}
        {drug.results.length > 0 && (
          <div>
            <h3 className="text-sm font-semibold">
              Criteria{drug.policy_id && <span className="font-normal text-muted-foreground"> · {drug.policy_id}</span>}
            </h3>
            <ul className="divide-y">
              {drug.results.map((r) => (
                <CriterionItem key={r.id} caseId={caseId} result={r} editable={editable} />
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
