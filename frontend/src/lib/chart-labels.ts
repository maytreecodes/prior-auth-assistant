// Plain labels built from the patient's chart (Task 24): where a chart citation comes from, and
// the synthetic patient's name. The chart is read defensively: any field may be missing.
import type { ChartCitation, FhirBundle, FhirResource } from "@/api/types";

const FALLBACK = "Patient chart";
const NO_PATIENT = "Synthetic patient";

const CONDITION_FIELDS: [string, string][] = [
  ["stage", "Stage"],
  ["extension", "Histology"],
  ["code", "Diagnosis"],
];

function text(value: unknown, ...path: (string | number)[]): string | null {
  let current: unknown = value;
  for (const step of path) {
    if (current === null || typeof current !== "object") return null;
    current = (current as Record<string | number, unknown>)[step];
  }
  return typeof current === "string" && current.trim() ? current.trim() : null;
}

function capitalised(s: string): string {
  return s[0]!.toUpperCase() + s.slice(1);
}

function withDate(name: string, date: string | null): string {
  return date ? `${name}, ${date.slice(0, 10)}` : name;
}

function findResource(bundle: FhirBundle, reference: string): FhirResource | null {
  const match = /^([A-Za-z]+)\/(.+)$/.exec(reference);
  if (!match) return null;
  const [, kind, id] = match;
  const found = (bundle.entry ?? []).find((e) => e.resource?.resourceType === kind && e.resource?.["id"] === id);
  return found?.resource ?? null;
}

/** "Pathology report, 2026-08-20", "EGFR biomarker test, 2026-10-06", "Stage"… or "Patient chart". */
export function citationLabel(bundle: FhirBundle | undefined, citation: ChartCitation): string {
  const r = bundle ? findResource(bundle, citation.resource) : null;
  if (!r) return FALLBACK;
  switch (r.resourceType) {
    case "DocumentReference": {
      const type = text(r, "type", "text");
      if (!type && !text(r, "date")) return "Clinical document";
      return withDate(capitalised(type ?? "Clinical document"), text(r, "date"));
    }
    case "Observation":
      return withDate(text(r, "code", "text") ?? "Test result", text(r, "effectiveDateTime"));
    case "Condition":
      return CONDITION_FIELDS.find(([field]) => citation.path.startsWith(field))?.[1] ?? "Diagnosis";
    case "MedicationRequest":
      return "Drug order";
    case "MedicationStatement":
      return "Prior treatment";
    default:
      return FALLBACK;
  }
}

const stripDigits = (s: string) => s.replace(/\d+/g, "").trim();

/** "Gabriel Turner (synthetic)": the official name (else the first), without Synthea's digits. */
export function patientName(bundle: FhirBundle | undefined): string {
  const patient = bundle?.entry?.map((e) => e.resource).find((r) => r?.resourceType === "Patient");
  const names = Array.isArray(patient?.["name"]) ? (patient["name"] as Record<string, unknown>[]) : [];
  const name = names.find((n) => n["use"] === "official") ?? names[0];
  if (!name) return NO_PATIENT;
  const given = Array.isArray(name["given"]) ? name["given"].filter((g): g is string => typeof g === "string") : [];
  const family = typeof name["family"] === "string" ? [name["family"]] : [];
  const full = [...given, ...family].map(stripDigits).filter(Boolean).join(" ");
  return full ? `${full} (synthetic)` : NO_PATIENT;
}
