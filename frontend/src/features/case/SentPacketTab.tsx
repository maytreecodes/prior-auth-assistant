// "Sent packet" tab (Task 25): what was sent to CoverMyMeds for this case, newest first, in plain
// words. The packet is the stored one (GET /cases/{id}/packets); rule names and verdict words come
// from the case's own results, chart labels from the chart. The raw JSON is in the Order & chart tab.
import { Send } from "lucide-react";
import { useCase, useChart, usePackets } from "@/api/queries";
import type { CaseDetail, CriterionResult, FhirBundle, PacketCriterion, PacketDrug, SentPacket } from "@/api/types";
import { EmptyState, ErrorAlert, Muted, ToneBadge } from "@/components/common";
import { STATUS_LABEL, STATUS_TONE, criterionVerdict, when } from "@/lib/format";
import { useUserName } from "@/lib/user-name";
import { ChartEvidence, SourceLine, documentTitle } from "./citations";

/** The case's results by "<hcpcs>|<criterion id>", to name each sent rule in words. */
function resultIndex(c: CaseDetail | undefined): Map<string, CriterionResult> {
  const index = new Map<string, CriterionResult>();
  for (const d of c?.drugs ?? []) for (const r of d.results) index.set(`${d.hcpcs}|${r.criterion_id}`, r);
  return index;
}

function Rule({
  rule,
  result,
  chart,
}: {
  rule: PacketCriterion;
  result: CriterionResult | undefined;
  chart: FhirBundle | undefined;
}) {
  const p = rule.policy_citation;
  // A rule the case no longer has (re-checked later) is named by its policy text, never its ID.
  const name = result?.plain_label ?? result?.criterion_text ?? p?.quote ?? "Policy rule";
  // The case result's kind; for a rule no longer on the case, the packet's (Task 34).
  const verdict = criterionVerdict(result?.kind ?? rule.kind ?? "criterion", rule.status);
  return (
    <li className="space-y-1 py-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <ToneBadge tone={verdict.tone}>{verdict.label}</ToneBadge>
        <span className="text-sm font-medium">{name}</span>
      </div>
      {p && <SourceLine parts={[documentTitle(p.document_title), p.section, p.page ? `p. ${p.page}` : null]} />}
      {rule.chart_citations.length > 0 && <ChartEvidence citations={rule.chart_citations} chart={chart} />}
    </li>
  );
}

/** PA needed, not needed, or never decided: an undecided drug is never shown as "not needed". */
function PaBadge({ required }: { required: boolean | null }) {
  if (required === null) return <ToneBadge tone="warning">PA need unknown</ToneBadge>;
  return <ToneBadge tone={required ? "info" : "neutral"}>{required ? "PA needed" : "PA not needed"}</ToneBadge>;
}

function Drug({
  drug,
  results,
  chart,
  headingId,
}: {
  drug: PacketDrug;
  results: Map<string, CriterionResult>;
  chart: FhirBundle | undefined;
  headingId: string;
}) {
  return (
    <section aria-labelledby={headingId} className="rounded-md border p-3">
      <h4 id={headingId} className="flex flex-wrap items-baseline gap-2 text-sm font-semibold">
        {drug.product}
        <span className="text-xs font-normal text-muted-foreground">billing code {drug.hcpcs}</span>
        {drug.dose && <span className="text-xs font-normal text-muted-foreground">{drug.dose}</span>}
        <PaBadge required={drug.pa_required} />
      </h4>
      {drug.criteria.length > 0 && (
        <ul className="divide-y">
          {drug.criteria.map((rule) => (
            <Rule
              key={rule.criterion_id}
              rule={rule}
              result={results.get(`${drug.hcpcs}|${rule.criterion_id}`)}
              chart={chart}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

function PacketCard({
  sent,
  first,
  planName,
  results,
  chart,
}: {
  sent: SentPacket;
  first: boolean;
  planName: string;
  results: Map<string, CriterionResult>;
  chart: FhirBundle | undefined;
}) {
  const userName = useUserName();
  const { packet } = sent;
  return (
    <article className="space-y-3 rounded-lg border bg-card p-4">
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Send className="size-4 text-muted-foreground" aria-hidden />
          <span className="font-medium">CoverMyMeds reference {sent.reference}</span>
          <ToneBadge tone="neutral">{first ? "First hand-off" : "Resubmission"}</ToneBadge>
          {sent.decision ? (
            <ToneBadge tone={STATUS_TONE[sent.decision]}>{STATUS_LABEL[sent.decision]}</ToneBadge>
          ) : (
            <ToneBadge tone="warning">Waiting for the insurer's decision</ToneBadge>
          )}
        </div>
        <Muted className="block text-xs">
          Sent by {userName(sent.submitted_by)} · {when(sent.submitted_at)}
        </Muted>
      </header>
      {packet.additional_information && (
        <p className="rounded-sm border-l-2 border-sky-400 bg-sky-50 px-2 py-1 text-sm dark:bg-sky-950/40">
          <span className="font-medium">Information added for the insurer: </span>
          {packet.additional_information}
        </p>
      )}
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-muted-foreground">Plan</dt>
          <dd>
            {planName} · Member ID {packet.patient.member_id ?? "—"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Diagnoses</dt>
          <dd>
            {packet.diagnoses.length === 0
              ? "—"
              : packet.diagnoses.map((d) => (
                  <div key={d.icd10}>
                    {d.icd10} {d.display}
                  </div>
                ))}
          </dd>
        </div>
      </dl>
      <div className="space-y-2">
        {packet.drugs.map((d) => (
          <Drug
            key={d.hcpcs}
            drug={d}
            results={results}
            chart={chart}
            headingId={`packet-${sent.reference}-${d.hcpcs}`}
          />
        ))}
      </div>
    </article>
  );
}

export function SentPacketTab({ caseId }: { caseId: string }) {
  const packets = usePackets(caseId);
  const detail = useCase(caseId);
  const chart = useChart(caseId);
  if (packets.error) return <ErrorAlert title="Couldn't load the sent packets" error={packets.error} />;
  if (packets.isPending) return <Muted>Loading…</Muted>;
  if (packets.data.length === 0) {
    return (
      <EmptyState title="Nothing sent yet">
        The packet sent to CoverMyMeds appears here after a person clicks "Approve and hand off".
      </EmptyState>
    );
  }
  const results = resultIndex(detail.data);
  const oldest = packets.data.length - 1;
  // A case keeps its plan, so the case's plan name is the packet's. Never fall back to the plan ID.
  const planName = detail.data?.plan_name ?? "—";
  return (
    <div className="space-y-3">
      {packets.data.map((sent, i) => (
        <PacketCard
          key={sent.reference}
          sent={sent}
          first={i === oldest}
          planName={planName}
          results={results}
          chart={chart.data}
        />
      ))}
    </div>
  );
}
