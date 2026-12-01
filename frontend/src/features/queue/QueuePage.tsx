import { Loader2 } from "lucide-react";
import { useQueue } from "@/api/queries";
import type { QueueItem } from "@/api/types";
import { EmptyState, ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { WORKING } from "@/config";
import { formatElapsed, useElapsed } from "@/lib/elapsed";
import { STATUS_LABEL, STATUS_TONE, caseRef, confidenceText, payerName, when } from "@/lib/format";
import { href } from "@/lib/route";

/** "· 0:42" since the case entered its status; nothing if the timestamp is unusable (Task 17). */
function Elapsed({ since }: { since: string }) {
  const elapsed = useElapsed(since);
  return elapsed === null ? null : <span className="tabular-nums">· {formatElapsed(elapsed)}</span>;
}

function Row({ item }: { item: QueueItem }) {
  const confidence = confidenceText(item.confidence_level, item.confidence_score);
  return (
    <TableRow aria-label={`${item.id} ${STATUS_LABEL[item.status]}`} className="cursor-pointer" onClick={() => (window.location.hash = href.case(item.id))}>
      <TableCell className="text-xs tabular-nums">
        <a href={href.case(item.id)} className="text-primary hover:underline" onClick={(e) => e.stopPropagation()}>
          Ref {caseRef(item.id)}
        </a>
      </TableCell>
      <TableCell>
        <div className="flex flex-wrap items-center gap-1.5">
          <ToneBadge tone={STATUS_TONE[item.status]}>
            {WORKING.has(item.status) && <Loader2 className="size-3 animate-spin" aria-hidden />}
            <span>{STATUS_LABEL[item.status]}</span>
            {WORKING.has(item.status) && <Elapsed since={item.updated_at} />}
          </ToneBadge>
          {item.used_unreviewed_criteria && (
            <ToneBadge tone="danger" className="bg-red-600 text-white border-red-600">
              Unreviewed criteria
            </ToneBadge>
          )}
        </div>
      </TableCell>
      <TableCell>
        <div>{payerName(item.payer)}</div>
        <Muted className="text-xs">{item.plan_name ?? item.plan_id ?? "—"}</Muted>
      </TableCell>
      <TableCell className="max-w-72 whitespace-normal">{item.products.length ? item.products.join(", ") : <Muted>—</Muted>}</TableCell>
      <TableCell>{confidence ?? <Muted>—</Muted>}</TableCell>
      <TableCell>
        <Muted className="text-xs">{when(item.updated_at)}</Muted>
      </TableCell>
    </TableRow>
  );
}

export function QueuePage() {
  const queue = useQueue();
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Work queue</h1>
        <Muted>Prior-authorization (PA) cases opened from EHR treatment-plan orders, newest first.</Muted>
      </div>
      {queue.error ? (
        <ErrorAlert title="Couldn't load the work queue" error={queue.error} />
      ) : queue.isPending ? (
        <Muted>Loading…</Muted>
      ) : queue.data.length === 0 ? (
        <EmptyState title="No cases yet">
          Cases appear here when an EHR order arrives. Use <strong>Simulate EHR order</strong> in the header to send one.
        </EmptyState>
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Case</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Insurer</TableHead>
                <TableHead>Drugs</TableHead>
                <TableHead>Confidence</TableHead>
                <TableHead>Updated</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {queue.data.map((item) => (
                <Row key={item.id} item={item} />
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
