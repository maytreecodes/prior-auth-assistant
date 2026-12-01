// Citation pieces shared by the case drugs (Task 21) and the sent packet (Task 25), so the
// "never show internal IDs" rule (Task 24) lives in one place.
import { FileText, Quote } from "lucide-react";
import type { ChartCitation, FhirBundle } from "@/api/types";
import { citationLabel } from "@/lib/chart-labels";

/** A cited document's title, never its internal ID (Task 24). */
export const documentTitle = (title: string | null | undefined) => title ?? "Insurer document";

export function SourceLine({ parts }: { parts: (string | null | undefined)[] }) {
  return (
    <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-muted-foreground">
      <FileText className="mt-0.5 size-3" aria-hidden />
      {parts.filter(Boolean).map((part, i) => (
        <span key={i}>{part}</span>
      ))}
    </div>
  );
}

export function ChartEvidence({ citations, chart }: { citations: ChartCitation[]; chart: FhirBundle | undefined }) {
  return (
    <div>
      <div className="font-medium">From the patient's chart</div>
      <ul className="mt-1 space-y-1" aria-label="Chart evidence">
        {citations.map((c) => (
          <li key={`${c.resource}-${c.path}`} className="flex gap-2">
            <Quote className="mt-0.5 size-3 shrink-0 text-muted-foreground" aria-hidden />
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
