// The coverage registry (design §11, D9): which policy document answers each payer × plan × drug,
// its version and retrieval date, and whether a person has reviewed the extracted criteria.
import { ExternalLink } from "lucide-react";
import { useCoverage } from "@/api/queries";
import type { CoverageRow } from "@/api/types";
import { EmptyState, ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { inWords, payerName } from "@/lib/format";

const CRITERIA_STATES: Record<string, string> = {
  refused_unreviewed: "not used until reviewed",
  active_unreviewed_demo: "used in the demo only",
};

function Review({ row }: { row: CoverageRow }) {
  if (row.reviewed_by && row.reviewed_on) {
    return (
      <ToneBadge tone="success">
        Reviewed by {row.reviewed_by} on {row.reviewed_on}
      </ToneBadge>
    );
  }
  const state = row.criteria_status && (CRITERIA_STATES[row.criteria_status] ?? inWords(row.criteria_status));
  return <ToneBadge tone="warning">Not reviewed{state ? ` (${state})` : ""}</ToneBadge>;
}

export function CoveragePage() {
  const coverage = useCoverage();
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Coverage</h1>
        <Muted>
          Which public policy document the assistant uses for each insurer, plan and drug. Criteria are used only after a person
          reviews them.
        </Muted>
      </div>
      {coverage.error ? (
        <ErrorAlert title="Couldn't load coverage" error={coverage.error} />
      ) : coverage.isPending ? (
        <Muted>Loading…</Muted>
      ) : coverage.data.length === 0 ? (
        <EmptyState title="No coverage yet">The policy documents haven't been loaded yet. Ask your administrator to load them.</EmptyState>
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Insurer</TableHead>
                <TableHead>Plan</TableHead>
                <TableHead>Drug</TableHead>
                <TableHead>Policy document</TableHead>
                <TableHead>Version</TableHead>
                <TableHead>Retrieved</TableHead>
                <TableHead>Criteria review</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {coverage.data.map((row) => (
                <TableRow key={`${row.plan_id}-${row.drug_id}`} aria-label={`${row.plan_id} ${row.drug_id}`}>
                  <TableCell>{payerName(row.payer_id)}</TableCell>
                  <TableCell className="text-xs">{row.plan_name ?? row.plan_id}</TableCell>
                  <TableCell>{row.drug_id}</TableCell>
                  <TableCell className="whitespace-normal">
                    <a href={/^https?:\/\//.test(row.url) ? row.url : undefined} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                      {row.title ?? "Insurer document"} <ExternalLink className="size-3" aria-hidden />
                    </a>
                    {row.document_status !== "current" && (
                      <ToneBadge tone="danger" className="ml-2">
                        {row.document_status}
                      </ToneBadge>
                    )}
                  </TableCell>
                  <TableCell className="max-w-64 whitespace-normal text-xs">
                    {row.version ?? "—"}
                    {row.version_changed && (
                      <div className="mt-1 text-amber-800">
                        The policy has changed since its rules were reviewed (reviewed: {row.reviewed_version}; now:{" "}
                        {row.version})
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="text-xs">{row.retrieved}</TableCell>
                  <TableCell>
                    <Review row={row} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
