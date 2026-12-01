// "Order & chart" tab (Task 22): the simulated EHR order the agent received and the synthetic
// chart it read. Readable first; "View raw FHIR" shows the exact JSON. Fields are read
// defensively: a missing one shows "—", never a crash.
import { type ReactNode, useId, useState } from "react";
import { useChart, useOrder, usePackets } from "@/api/queries";
import type { CaseOrder, FhirBundle, FhirResource } from "@/api/types";
import { ErrorAlert, Muted } from "@/components/common";
import { Button } from "@/components/ui/button";

const DASH = "—";
const SECTION_TYPES = new Set(["Patient", "Coverage", "Condition", "MedicationRequest", "DocumentReference"]);

/** Follow a path of keys and array indexes; a string at the end, or null. */
function textAt(value: unknown, ...path: (string | number)[]): string | null {
  let v = value;
  for (const key of path) {
    if (v === null || typeof v !== "object") return null;
    v = (v as Record<string | number, unknown>)[key];
  }
  return typeof v === "string" && v.trim() ? v : null;
}

/** "2026-06-03T15:21:09+00:00" → "2026-06-03"; anything else unchanged. */
function dateOnly(value: string | null): string | null {
  return value && /^\d{4}-\d{2}-\d{2}T/.test(value) ? value.slice(0, 10) : value;
}

function ageOn(birthDate: string | null, today: Date): string | null {
  const born = birthDate ? new Date(`${birthDate}T00:00:00Z`) : null;
  if (!born || Number.isNaN(born.getTime())) return null;
  let age = today.getUTCFullYear() - born.getUTCFullYear();
  const beforeBirthday =
    today.getUTCMonth() < born.getUTCMonth() ||
    (today.getUTCMonth() === born.getUTCMonth() && today.getUTCDate() < born.getUTCDate());
  if (beforeBirthday) age -= 1;
  return age >= 0 ? String(age) : null;
}

function decodeNote(data: string | null): string | null {
  if (!data) return null;
  try {
    const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return null;
  }
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="space-y-1">
      <h4 id={id} className="text-sm font-semibold">
        {title}
      </h4>{" "}
      {/* the spaces keep heading, label and value apart in the page text (and for screen readers) */}
      {children}
    </section>
  );
}

function Fields({ rows }: { rows: [string, string | null][] }) {
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt> <dd>{value ?? DASH}</dd>{" "}
        </div>
      ))}
    </dl>
  );
}

function Items({ items, render }: { items: FhirResource[]; render: (r: FhirResource) => ReactNode }) {
  if (items.length === 0) return <Muted className="text-xs">None in the chart</Muted>;
  return (
    <ul className="space-y-2 text-sm">
      {items.map((r, i) => (
        <li key={textAt(r, "id") ?? i} className="rounded-md border p-2">
          {render(r)}
        </li>
      ))}
    </ul>
  );
}

function OrderView({ order }: { order: CaseOrder }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="space-y-2 rounded-md border bg-card p-3">
      <h3 id={id} className="font-semibold">
        Simulated EHR order
      </h3>
      <Muted className="block text-xs">
        {order.kind === "regimen_change" ? "Regimen change" : "New order"} · ordered on {order.ordered_on}
        {order.replaces_case_id && ` · replaces case ${order.replaces_case_id}`}
      </Muted>
      <ul className="space-y-1 text-sm">
        {order.drugs.map((d, i) => (
          <li key={`${d.hcpcs}-${i}`}>
            <span className="font-medium">{d.product_name ?? "Unnamed drug"}</span>{" "}
            <span className="font-mono text-xs text-muted-foreground">billing code {d.hcpcs}</span> · {d.dose ?? DASH}
          </li>
        ))}
      </ul>
    </section>
  );
}

function ChartView({ bundle }: { bundle: FhirBundle }) {
  const resources = (bundle.entry ?? []).map((e) => e.resource).filter((r): r is FhirResource => !!r?.resourceType);
  const of = (type: string) => resources.filter((r) => r.resourceType === type);
  const patient = of("Patient")[0];
  const others = resources.filter((r) => !SECTION_TYPES.has(r.resourceType)).length;
  return (
    <section className="space-y-3 rounded-md border bg-card p-3">
      <h3 className="font-semibold">Synthetic patient chart: not real data</h3>
      <Section title="Patient">
        <Fields
          rows={[
            ["Age", ageOn(textAt(patient, "birthDate"), new Date())],
            ["Sex", textAt(patient, "gender")],
          ]}
        />
      </Section>
      <Section title="Insurance">
        <Items
          items={of("Coverage")}
          render={(c) => (
            <Fields
              rows={[
                ["Insurer", textAt(c, "payor", 0, "display")],
                ["Plan", textAt(c, "class", 0, "value")],
                ["Member ID", textAt(c, "subscriberId")],
              ]}
            />
          )}
        />
      </Section>
      <Section title="Diagnoses">
        <Items
          items={of("Condition")}
          render={(c) => (
            <Fields
              rows={[
                ["Diagnosis", textAt(c, "code", "text")],
                ["Stage", textAt(c, "stage", 0, "summary", "text")],
                ["Onset", dateOnly(textAt(c, "onsetDateTime"))],
              ]}
            />
          )}
        />
      </Section>
      <Section title="Medication orders">
        <Items
          items={of("MedicationRequest")}
          render={(m) => (
            <Fields
              rows={[
                ["Drug", textAt(m, "medicationCodeableConcept", "text")],
                ["Billing code", textAt(m, "medicationCodeableConcept", "coding", 0, "code")],
                ["Dose", textAt(m, "dosageInstruction", 0, "text")],
                ["Status", textAt(m, "status")],
              ]}
            />
          )}
        />
      </Section>
      <Section title="Notes">
        <Items
          items={of("DocumentReference")}
          render={(n) => (
            <div className="space-y-1">
              <Muted className="block text-xs">
                {textAt(n, "type", "text") ?? "Note"} · {dateOnly(textAt(n, "date")) ?? DASH}
              </Muted>
              <p className="whitespace-pre-wrap">
                {decodeNote(textAt(n, "content", 0, "attachment", "data")) ?? "(couldn't read this note)"}
              </p>
            </div>
          )}
        />
      </Section>
      <Section title="Other records">
        <Muted className="text-xs">
          {others === 0
            ? "None in the chart"
            : `${others} other record${others === 1 ? "" : "s"} (e.g. lab results), shown in the raw view`}
        </Muted>
      </Section>
    </section>
  );
}

function RawJson({ title, value }: { title: string; value: unknown }) {
  return (
    <div>
      <div className="text-xs font-medium">{title}</div>
      <pre className="max-h-96 overflow-auto rounded bg-muted p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap">
        {JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}

export function OrderChartTab({ caseId }: { caseId: string }) {
  const order = useOrder(caseId);
  const chart = useChart(caseId);
  const packets = usePackets(caseId);
  const [raw, setRaw] = useState(false);
  const rawId = useId();
  return (
    <div className="space-y-4">
      {order.error && <ErrorAlert title="Couldn't load the order" error={order.error} />}
      {chart.error && <ErrorAlert title="Couldn't load the chart" error={chart.error} />}
      {(order.isPending || chart.isPending) && !order.error && !chart.error && (
        <Muted>
          <span role="status">Loading…</span>
        </Muted>
      )}
      <div className="grid gap-4 lg:grid-cols-[1fr_2fr]">
        <div>{order.data && <OrderView order={order.data} />}</div>
        <div>{chart.data && <ChartView bundle={chart.data} />}</div>
      </div>
      {order.data && chart.data && (
        <div className="space-y-2">
          <Button
            size="sm"
            variant="outline"
            aria-expanded={raw}
            aria-controls={raw ? rawId : undefined}
            onClick={() => setRaw(!raw)}
          >
            {raw ? "Hide raw FHIR" : "View raw FHIR"}
          </Button>
          {raw && (
            <div id={rawId} className="grid gap-2 lg:grid-cols-2">
              <RawJson title="EHR order event (JSON; product names added from the drug registry)" value={order.data} />
              <RawJson title="Chart bundle (FHIR JSON)" value={chart.data} />
            </div>
          )}
        </div>
      )}
      {packets.data && packets.data.length > 0 && (
        <section aria-label="Sent packets" className="space-y-2">
          <h3 className="text-sm font-semibold">Sent packets (raw JSON)</h3>
          {packets.data.map((p) => (
            <RawJson key={p.reference} title={`${p.reference} · ${p.submitted_at}`} value={p.packet} />
          ))}
        </section>
      )}
    </div>
  );
}
