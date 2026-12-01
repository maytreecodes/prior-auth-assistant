// Outbox, Audit trail, Logs and Order & chart tabs (design §13, Task 22): what will be sent, and why the agent did what it did.
// Outbox and Audit trail speak plainly; raw step details fold under "Technical details" (Task 24).
// Logs and Order & chart are the developer views.
import { Mail } from "lucide-react";
import { useAudit, useLogs, useOutbox, useSendDraft } from "@/api/queries";
import type { AgentStep, CaseStatus, OutboxItem } from "@/api/types";
import { EmptyState, ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { STATUS_LABEL, actionLabel, outboxKindLabel, recipientName, stepLabel, when } from "@/lib/format";
import { useUserName } from "@/lib/user-name";
import { OrderChartTab } from "./OrderChartTab";
import { SentPacketTab } from "./SentPacketTab";

function Json({ value }: { value: unknown }) {
  return (
    <pre className="max-h-64 overflow-auto rounded bg-muted p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

function OutboxCard({ item }: { item: OutboxItem }) {
  const send = useSendDraft();
  const userName = useUserName();
  return (
    <li className="space-y-2 rounded-md border bg-card p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Mail className="size-4 text-muted-foreground" aria-hidden />
        <span className="font-medium">To: {recipientName(item.recipient)}</span>
        <ToneBadge tone="neutral">{outboxKindLabel(item.kind)}</ToneBadge>
        <ToneBadge tone={item.status === "sent" ? "success" : "warning"}>{item.status === "sent" ? "Sent" : "Draft"}</ToneBadge>
        <Muted className="text-xs">{item.generated_by === "llm" ? "drafted by the assistant" : "from a template"}</Muted>
      </div>
      <div className="text-sm font-medium">{item.subject}</div>
      <p className="text-sm whitespace-pre-wrap">{item.body}</p>
      {item.status === "draft" ? (
        <Button size="sm" variant="outline" disabled={send.isPending} onClick={() => send.mutate(item.id)}>
          Send (simulated)
        </Button>
      ) : (
        <Muted className="block text-xs">
          Sent by {userName(item.sent_by)} · {when(item.sent_at)}
        </Muted>
      )}
      {send.error && <ErrorAlert title="Couldn't send" error={send.error} />}
    </li>
  );
}

function Outbox({ caseId }: { caseId: string }) {
  const outbox = useOutbox(caseId);
  if (outbox.error) return <ErrorAlert title="Couldn't load the outbox" error={outbox.error} />;
  if (outbox.isPending) return <Muted>Loading…</Muted>;
  if (outbox.data.length === 0) return <EmptyState title="Nothing to send">Document requests and care-team notes appear here as drafts.</EmptyState>;
  return (
    <ul className="space-y-2">
      {outbox.data.map((item) => (
        <OutboxCard key={item.id} item={item} />
      ))}
    </ul>
  );
}

function Step({ step }: { step: AgentStep }) {
  return (
    <li className="space-y-1 py-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-sm font-medium">{stepLabel(step.node)}</span>
        {step.confidence && <Muted className="text-xs">confidence {step.confidence}</Muted>}
        <Muted className="ml-auto text-xs">{when(step.at)}</Muted>
      </div>
      <details className="text-xs">
        <summary className="cursor-pointer text-muted-foreground">Technical details</summary>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <span className="font-mono">{step.node}</span>
          {step.prompt_id && (
            <ToneBadge tone="info">{`${step.prompt_id} v${step.prompt_version}`}</ToneBadge>
          )}
          {step.model && (
            <Muted className="text-xs">
              {step.provider} · {step.model}
            </Muted>
          )}
          {step.latency_ms !== null && <Muted className="text-xs">{step.latency_ms} ms</Muted>}
        </div>
        <div className="mt-1 grid gap-2 md:grid-cols-2">
          <Json value={step.inputs} />
          <Json value={step.output} />
        </div>
        {step.retrieved_chunk_ids.length > 0 && <Muted className="text-xs">Retrieved policy chunks: {step.retrieved_chunk_ids.join(", ")}</Muted>}
        {step.raw_output && <Json value={step.raw_output} />}
      </details>
    </li>
  );
}

/** A transition's reason; a bare status code (e.g. "READY_FOR_REVIEW") in its plain words. */
const reasonText = (reason: string) => (reason in STATUS_LABEL ? STATUS_LABEL[reason as CaseStatus] : reason);

function AuditTrail({ caseId }: { caseId: string }) {
  const audit = useAudit(caseId);
  const userName = useUserName();
  if (audit.error) return <ErrorAlert title="Couldn't load the audit trail" error={audit.error} />;
  if (audit.isPending) return <Muted>Loading…</Muted>;
  const { transitions, steps, human_actions } = audit.data;
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
      <section className="space-y-4">
        <div>
          <h3 className="mb-1 text-sm font-semibold">Status changes</h3>
          <ol className="space-y-2 text-xs">
            {transitions.map((t, i) => (
              <li key={i} className="border-l-2 pl-2">
                <span className="font-medium">{`${t.from_status ? STATUS_LABEL[t.from_status] : "Start"} → ${STATUS_LABEL[t.to_status]}`}</span>
                <div className="text-muted-foreground">
                  {userName(t.actor)} · {when(t.at)}
                </div>
                <div>{reasonText(t.reason)}</div>
              </li>
            ))}
          </ol>
        </div>
        <div>
          <h3 className="mb-1 text-sm font-semibold">People's actions</h3>
          {human_actions.length === 0 ? (
            <Muted className="text-xs">None yet.</Muted>
          ) : (
            <ol className="space-y-1 text-xs">
              {human_actions.map((a, i) => (
                <li key={i}>
                  <span className="font-medium">{userName(a.actor)}</span> {actionLabel(a.action)} · {when(a.at)}
                </li>
              ))}
            </ol>
          )}
        </div>
      </section>
      <section>
        <h3 className="mb-1 text-sm font-semibold">Agent steps</h3>
        <ol className="divide-y">
          {steps.map((s, i) => (
            <Step key={i} step={s} />
          ))}
        </ol>
      </section>
    </div>
  );
}

function Logs({ caseId }: { caseId: string }) {
  const logs = useLogs(caseId);
  if (logs.error) return <ErrorAlert title="Couldn't load the logs (they're off outside the demo)" error={logs.error} />;
  if (logs.isPending) return <Muted>Loading…</Muted>;
  if (logs.data.length === 0) return <EmptyState title="No log lines for this case" />;
  return (
    <ol className="space-y-1 font-mono text-[11px]">
      {logs.data.map((line, i) => {
        const { timestamp, level, event, ...rest } = line;
        return (
          <li key={i} className="flex gap-2">
            <span className="text-muted-foreground">{String(timestamp ?? "")}</span>
            <span className="uppercase">{String(level ?? "")}</span>
            <span className="font-medium">{String(event ?? "")}</span>
            <span className="truncate text-muted-foreground">{JSON.stringify(rest)}</span>
          </li>
        );
      })}
    </ol>
  );
}

export function CaseTabs({ caseId }: { caseId: string }) {
  return (
    <Tabs defaultValue="outbox">
      <TabsList>
        <TabsTrigger value="outbox">Outbox</TabsTrigger>
        <TabsTrigger value="packet">Sent packet</TabsTrigger>
        <TabsTrigger value="audit">Audit trail</TabsTrigger>
        <TabsTrigger value="logs">Logs</TabsTrigger>
        <TabsTrigger value="order">Order &amp; chart</TabsTrigger>
      </TabsList>
      <TabsContent value="outbox" className="pt-2">
        <Outbox caseId={caseId} />
      </TabsContent>
      <TabsContent value="packet" className="pt-2">
        <SentPacketTab caseId={caseId} />
      </TabsContent>
      <TabsContent value="audit" className="pt-2">
        <AuditTrail caseId={caseId} />
      </TabsContent>
      <TabsContent value="logs" className="pt-2">
        <Logs caseId={caseId} />
      </TabsContent>
      <TabsContent value="order" className="pt-2">
        <OrderChartTab caseId={caseId} />
      </TabsContent>
    </Tabs>
  );
}
