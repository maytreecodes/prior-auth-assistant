// "Simulate EHR order" (design §13.1): stands in for an oncologist signing a treatment plan.
// The backend builds a real EHR order event and posts it through the production event path.
import { CheckCircle2, Shuffle } from "lucide-react";
import { useState } from "react";
import { useRegimens, useResendEvent, useScenarios, useSimulateOrder } from "@/api/queries";
import type { Scenario, SimulatedOrder } from "@/api/types";
import { ErrorAlert, Muted, SimulationButton } from "@/components/common";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { payerName, scenarioName } from "@/lib/format";
import { href } from "@/lib/route";

function ScenarioCard({ scenario, onSend, busy }: { scenario: Scenario; onSend: () => void; busy: boolean }) {
  return (
    <li className="flex items-start justify-between gap-3 rounded-md border bg-card p-3">
      <div className="min-w-0 space-y-1">
        <div className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{scenarioName(scenario.id)}</div>
        <div className="text-sm font-medium">{scenario.title}</div>
        <Muted className="text-xs">
          {payerName(scenario.payer)} · {scenario.plan_name ?? scenario.plan}
          {scenario.cancer && <> · {scenario.cancer}</>}
        </Muted>
        {scenario.expected_path && (
          <div className="text-xs">
            <span className="font-medium">Expected: </span>
            {scenario.expected_path}
          </div>
        )}
      </div>
      <SimulationButton size="sm" onClick={onSend} disabled={busy} aria-label={`Simulation: send order for ${scenarioName(scenario.id)}`}>
        Send order
      </SimulationButton>
    </li>
  );
}

const pick = <T,>(items: T[]): T | undefined => items[Math.floor(Math.random() * items.length)];

/** Each insurer at least one prepared patient has, sorted by its display name (Task 30 AC1). */
const insurersOf = (scenarios: Scenario[]) =>
  [...new Set(scenarios.map((s) => s.payer))].sort((a, b) => payerName(a).localeCompare(payerName(b)));

function CustomOrder({ scenarios, onSend, busy }: { scenarios: Scenario[]; onSend: (p: string, c: string[]) => void; busy: boolean }) {
  const [insurer, setInsurer] = useState<string>("");
  const [patient, setPatient] = useState<string>("");
  const [regimen, setRegimen] = useState<string>("");
  // Supported regimens come from config (GET /simulation/regimens, Task 31).
  const served = useRegimens();
  const regimens = served.data ?? [];
  const insurers = insurersOf(scenarios);
  // An insurer no longer in a refetched list counts as not chosen.
  const current = insurers.includes(insurer) ? insurer : "";
  const patients = scenarios.filter((s) => s.payer === current);
  const chosen = patients.some((s) => s.patient_id === patient) ? patient : "";
  const chooseInsurer = (next: string) => {
    setInsurer(next);
    if (!scenarios.some((s) => s.payer === next && s.patient_id === patient)) setPatient("");
  };
  const randomise = () => {
    const i = current || pick(insurers);
    const s = pick(scenarios.filter((x) => x.payer === i));
    const r = pick(regimens);
    if (!i || !s || !r) return;
    setInsurer(i);
    setPatient(s.patient_id);
    setRegimen(r.name);
  };
  const codes = regimens.find((r) => r.name === regimen)?.codes;
  return (
    <section aria-labelledby="custom-order" className="space-y-3">
      <h3 id="custom-order" className="text-sm font-semibold">
        Custom order
      </h3>
      <Muted className="block text-xs">
        Choose an insurer, then one of its prepared patients (insurance comes from each patient's synthetic coverage) and a
        supported regimen. A random mix often lacks the evidence its policy needs, so it usually lands in Needs documents or Needs
        human review.
      </Muted>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor="custom-insurer">Insurer</Label>
          <Select value={current} onValueChange={chooseInsurer} disabled={insurers.length === 0}>
            <SelectTrigger id="custom-insurer" className="w-full">
              <SelectValue placeholder="Choose an insurer" />
            </SelectTrigger>
            <SelectContent>
              {insurers.map((p) => (
                <SelectItem key={p} value={p}>
                  {payerName(p)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="custom-patient">Patient (synthetic)</Label>
          <Select value={chosen} onValueChange={setPatient} disabled={!current}>
            <SelectTrigger id="custom-patient" className="w-full">
              <SelectValue placeholder="Choose a patient" />
            </SelectTrigger>
            <SelectContent>
              {patients.map((s) => (
                <SelectItem key={s.id} value={s.patient_id}>
                  {scenarioName(s.id)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1 sm:col-span-2">
          <Label htmlFor="custom-regimen">Regimen</Label>
          <Select value={regimen} onValueChange={setRegimen} disabled={regimens.length === 0}>
            <SelectTrigger id="custom-regimen" className="w-full">
              <SelectValue placeholder="Choose a regimen" />
            </SelectTrigger>
            <SelectContent>
              {regimens.map((r) => (
                <SelectItem key={r.name} value={r.name}>
                  {r.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {served.data?.length === 0 && <Muted className="block text-xs">No regimens are set up in config/payers.yaml.</Muted>}
        </div>
      </div>
      {served.error && <ErrorAlert title="Couldn't load the regimens" error={served.error} />}
      <div className="flex gap-2">
        <SimulationButton size="sm" onClick={randomise}>
          <Shuffle aria-hidden /> Randomise
        </SimulationButton>
        <SimulationButton size="sm" disabled={busy || !chosen || !codes} onClick={() => codes && onSend(chosen, codes)}>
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
        {order.duplicate ? "Already received." : "Order sent."}{" "}
        <a className="underline" href={href.case(order.case_id)} onClick={onDone}>
          Open the case
        </a>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <SimulationButton size="sm" disabled={resend.isPending} onClick={() => resend.mutate(order.event)}>
          Resend last event
        </SimulationButton>
        <Muted className="text-xs">Sends the same order again, as an EHR retrying after a network error would.</Muted>
      </div>
      {resend.data && (
        <p className="text-emerald-900">
          {resend.data.duplicate ? "Same case, no duplicate created." : "A new case was created."}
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
