import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Info, Loader2 } from "lucide-react";
import { useEffect, useRef } from "react";
import { useCase, useChart } from "@/api/queries";
import type { CaseDetail, FhirBundle } from "@/api/types";
import { ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { WORKING } from "@/config";
import { patientName } from "@/lib/chart-labels";
import { STATUS_LABEL, STATUS_TONE, caseRef, confidenceText, payerName } from "@/lib/format";
import { href } from "@/lib/route";
import { ActionsPanel } from "./ActionsPanel";
import { CaseProgress } from "./CaseProgress";
import { CaseTabs } from "./CaseTabs";
import { DrugSection } from "./DrugSection";

/** "carboplatin, pemetrexed, Keytruda · Aetna Commercial" (Task 24): what a coordinator recognises. */
function caseTitle(c: CaseDetail): string {
  const products = c.drugs.map((d) => d.product).join(", ") || "New order";
  return [products, c.plan_name ?? c.plan_id].filter(Boolean).join(" · ");
}

function Summary({ c, chart }: { c: CaseDetail; chart: FhirBundle | undefined }) {
  const confidence = confidenceText(c.confidence_level, c.confidence_score);
  const facts: [string, string][] = [
    ["Insurer", payerName(c.payer)],
    ["Plan", c.plan_name ?? c.plan_id ?? "—"],
    ["Member ID", c.member_id ?? "—"],
    ["Plan in program", c.plan_in_program === null ? "Unknown" : c.plan_in_program ? "Yes" : "No"],
    ["Ordered on", c.ordered_on ?? "—"],
    ["Patient", patientName(chart)],
    ["Confidence", confidence ?? "—"],
  ];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-lg font-semibold">{caseTitle(c)}</h1>
        <span className="text-xs text-muted-foreground tabular-nums">Ref {caseRef(c.id)}</span>
        <ToneBadge tone={STATUS_TONE[c.status]}>
          {WORKING.has(c.status) && <Loader2 className="size-3 animate-spin" aria-hidden />}
          {STATUS_LABEL[c.status]}
        </ToneBadge>
        {c.used_unreviewed_criteria && (
          <ToneBadge tone="danger" className="border-red-600 bg-red-600 text-white">
            Unreviewed criteria · demo only
          </ToneBadge>
        )}
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4 xl:grid-cols-7">
        {facts.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="truncate" title={value}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {c.reasons.length > 0 && (
        <ul className="space-y-1 text-sm">
          {c.reasons.map((r, i) => (
            <li key={`${i}-${r}`} className="rounded-md bg-muted/60 px-3 py-1.5">
              {r}
            </li>
          ))}
        </ul>
      )}
      <div role="note" className="flex items-start gap-2 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
        <span>{c.plan_note}</span>
      </div>
    </div>
  );
}

/** When the case changes status (e.g. CHECKING → NEEDS_DOCS), its tabs re-read: new drafts,
 * steps and log lines arrive with the new status. */
function useRefreshTabsOnStatusChange(caseId: string, status: string | undefined) {
  const client = useQueryClient();
  const previous = useRef(status);
  useEffect(() => {
    if (previous.current !== undefined && status !== undefined && previous.current !== status) {
      for (const tab of ["outbox", "audit", "logs"]) void client.invalidateQueries({ queryKey: ["case", caseId, tab] });
    }
    previous.current = status;
  }, [client, caseId, status]);
}

export function CasePage({ caseId }: { caseId: string }) {
  const query = useCase(caseId);
  const chart = useChart(caseId);
  useRefreshTabsOnStatusChange(caseId, query.data?.status);
  const back = (
    <a href={href.queue} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> Work queue
    </a>
  );
  if (query.error) {
    return (
      <div className="space-y-4">
        {back}
        <ErrorAlert title="Couldn't load this case" error={query.error} />
      </div>
    );
  }
  if (query.isPending) return <Muted>Loading…</Muted>;
  const c = query.data;
  const working = WORKING.has(c.status);
  return (
    <div className="space-y-6">
      {back}
      <Summary c={c} chart={chart.data} />
      {working ? (
        <CaseProgress c={c} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
          <div className="space-y-4">
            {c.drugs.map((d) => (
              <DrugSection key={d.id} caseId={c.id} drug={d} editable={c.status === "READY_FOR_REVIEW"} chart={chart.data} />
            ))}
          </div>
          <div className="lg:sticky lg:top-4 lg:self-start">
            <ActionsPanel c={c} />
          </div>
        </div>
      )}
      <CaseTabs caseId={c.id} />
    </div>
  );
}
