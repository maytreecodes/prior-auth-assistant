// "Simulate EHR order" (design §13.1): stands in for an oncologist signing a treatment plan.
// The backend builds a real EHR order event and posts it through the production event path.
import { CheckCircle2, Shuffle } from "lucide-react";
import { useState } from "react";
import { useResendEvent, useScenarios, useSimulateOrder } from "@/api/queries";
import type { Scenario, SimulatedOrder } from "@/api/types";
import { ErrorAlert, Muted, SimulationButton } from "@/components/common";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { payerName } from "@/lib/format";
import { href } from "@/lib/route";

// Supported regimens for a custom order (public HCPCS codes; data/catalog has the full list).
const REGIMENS = [
  { name: "Carboplatin + pemetrexed + Keytruda", codes: ["J9045", "J9305", "J9271"] },
  { name: "Keytruda alone", codes: ["J9271"] },
  { name: "FOLFOX + Mvasi", codes: ["J9263", "J0640", "J9190", "Q5107"] },
  { name: "FOLFIRI + Mvasi", codes: ["J9206", "J0640", "J9190", "Q5107"] },
];

function ScenarioCard({ scenario, onSend, busy }: { scenario: Scenario; onSend: () => void; busy: boolean }) {
  return (
    <li className="flex items-start justify-between gap-3 rounded-md border bg-card p-3">
      <div className="min-w-0 space-y-1">
        <div className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{scenario.id}</div>
        <div className="text-sm font-medium">{scenario.title}</div>
        <Muted className="text-xs">
          {payerName(scenario.payer)} · {scenario.plan}
          {scenario.cancer && <> · {scenario.cancer}</>}
        </Muted>
        {scenario.expected_path && (
          <div className="text-xs">
            <span className="font-medium">Expected: </span>
            {scenario.expected_path}
          </div>
        )}
      </div>
      <SimulationButton size="sm" onClick={onSend} disabled={busy} aria-label={`Simulation: send order for ${scenario.id}`}>
        Send order
      </SimulationButton>
    </li>
  );
}

function CustomOrder({ scenarios, onSend, busy }: { scenarios: Scenario[]; onSend: (p: string, c: string[]) => void; busy: boolean }) {
  const [patient, setPatient] = useState<string>("");
  const [regimen, setRegimen] = useState<string>("");
  const randomise = () => {
    const s = scenarios[Math.floor(Math.random() * scenarios.length)];
    const r = REGIMENS[Math.floor(Math.random() * REGIMENS.length)];
    if (s) setPatient(s.patient_id);
    if (r) setRegimen(r.name);
  };
  const codes = REGIMENS.find((r) => r.name === regimen)?.codes;
  return (
    <section aria-labelledby="custom-order" className="space-y-3">
      <h3 id="custom-order" className="text-sm font-semibold">
        Custom order
      </h3>
      <Muted className="block text-xs">
        Any prepared patient with a supported regimen. The insurer comes from the patient's coverage. A random mix often lacks the
        evidence its policy needs, so it usually lands in Needs documents or Needs human review.
      </Muted>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor="custom-patient">Patient (synthetic)</Label>
          <Select value={patient} onValueChange={setPatient}>
            <SelectTrigger id="custom-patient" className="w-full">
              <SelectValue placeholder="Choose a patient" />
            </SelectTrigger>
            <SelectContent>
              {scenarios.map((s) => (
                <SelectItem key={s.id} value={s.patient_id}>
                  {s.id} · {payerName(s.payer)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="custom-regimen">Regimen</Label>
          <Select value={regimen} onValueChange={setRegimen}>
            <SelectTrigger id="custom-regimen" className="w-full">
              <SelectValue placeholder="Choose a regimen" />
            </SelectTrigger>
            <SelectContent>
              {REGIMENS.map((r) => (
                <SelectItem key={r.name} value={r.name}>
                  {r.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      <div className="flex gap-2">
        <SimulationButton size="sm" onClick={randomise}>
          <Shuffle aria-hidden /> Randomise
        </SimulationButton>
        <SimulationButton size="sm" disabled={busy || !patient || !codes} onClick={() => codes && onSend(patient, codes)}>
          Send custom order
        </SimulationButton>
      </div>
    </section>
  );
}

function Result({ order, onDone }: { order: SimulatedOrder; onDone: () => void }) {
  const resend = useResendEvent();
  return (
    <div className="space-y-3 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm">
      <div className="flex items-center gap-2 font-medium text-emerald-900">
        <CheckCircle2 className="size-4" aria-hidden />
        {order.duplicate ? "Already received:" : "Order sent. Case"}{" "}
        <a className="underline" href={href.case(order.case_id)} onClick={onDone}>
          {order.case_id}
        </a>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <SimulationButton size="sm" disabled={resend.isPending} onClick={() => resend.mutate(order.event)}>
          Resend last event
        </SimulationButton>
        <Muted className="text-xs">Sends the same event ID again, as a retrying EHR would (golden case G13).</Muted>
      </div>
      {resend.data && (
        <p className="text-emerald-900">
          {resend.data.duplicate
            ? `Same case (${resend.data.case_id}), no duplicate created.`
            : `A new case was created (${resend.data.case_id}).`}
        </p>
      )}
      {resend.error && <ErrorAlert title="Couldn't resend the event" error={resend.error} />}
    </div>
  );
}

export function SimulateOrderDialog() {
  const [open, setOpen] = useState(false);
  const scenarios = useScenarios();
  const order = useSimulateOrder();
  const all = scenarios.data ?? [];
  const demo = all.filter((s) => s.id.startsWith("demo-"));
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) order.reset();
      }}
    >
      <DialogTrigger asChild>
        <SimulationButton size="sm">Simulate EHR order</SimulationButton>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Simulation: Simulate EHR order</DialogTitle>
          <DialogDescription>
            Stands in for an oncologist signing a treatment plan in the EHR. It sends a real order event through the same path a
            live EHR integration would use. Patients are synthetic.
          </DialogDescription>
        </DialogHeader>
        {order.data && <Result order={order.data} onDone={() => setOpen(false)} />}
        {order.error && <ErrorAlert title="Couldn't send the order" error={order.error} />}
        {scenarios.error && <ErrorAlert title="Couldn't load the scenarios" error={scenarios.error} />}
        <section aria-labelledby="demo-scenarios" className="space-y-2">
          <h3 id="demo-scenarios" className="text-sm font-semibold">
            Demo scenarios
          </h3>
          <ul className="space-y-2">
            {demo.map((s) => (
              <ScenarioCard key={s.id} scenario={s} busy={order.isPending} onSend={() => order.mutate({ scenario_id: s.id })} />
            ))}
          </ul>
        </section>
        <Separator />
        <CustomOrder
          scenarios={all}
          busy={order.isPending}
          onSend={(patient_id, hcpcs) => order.mutate({ patient_id, hcpcs })}
        />
      </DialogContent>
    </Dialog>
  );
}
