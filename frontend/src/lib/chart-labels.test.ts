// Task 24 AC1 and AC6: plain labels for chart citations and the patient's display name, built
// from the chart bundle (GET /cases/{id}/chart). Pure functions, so every edge case is tested here.
import { describe, expect, it } from "vitest";
import type { ChartCitation, FhirBundle, FhirResource } from "@/api/types";
import { citationLabel, patientName } from "@/lib/chart-labels";

function bundle(...resources: Record<string, unknown>[]): FhirBundle {
  return { resourceType: "Bundle", entry: resources.map((resource) => ({ resource: resource as FhirResource })) };
}

const cite = (resource: string, path: string): ChartCitation => ({ resource, path, quote: "synthetic quote" });

const PATH_REPORT = {
  resourceType: "DocumentReference",
  id: "syn-1-path-report",
  type: { text: "Pathology report" },
  date: "2026-08-20",
  content: [{ attachment: { data: "c3ludGhldGlj" } }],
};
const EGFR = {
  resourceType: "Observation",
  id: "syn-1-egfr",
  code: { text: "EGFR mutation test" },
  effectiveDateTime: "2026-10-06",
  valueCodeableConcept: { text: "not detected" },
};
const DIAGNOSIS = {
  resourceType: "Condition",
  id: "syn-1-dx",
  code: { text: "Malignant neoplasm of lung" },
  stage: [{ summary: { text: "Stage IV" } }],
  extension: [{ valueCodeableConcept: { text: "Adenocarcinoma" } }],
};
const ORDER = { resourceType: "MedicationRequest", id: "syn-1-mr-pembrolizumab", medicationCodeableConcept: { text: "pembrolizumab" } };
const PRIOR = { resourceType: "MedicationStatement", id: "syn-1-prior-nivolumab", medicationCodeableConcept: { text: "nivolumab" } };

const CHART = bundle(PATH_REPORT, EGFR, DIAGNOSIS, ORDER, PRIOR);

describe("AC1: citationLabel names the chart resource a citation comes from", () => {
  it("test_ac1_document_shows_its_type_and_date", () => {
    expect(citationLabel(CHART, cite("DocumentReference/syn-1-path-report", "content[0].attachment.data"))).toBe(
      "Pathology report, 2026-08-20",
    );
  });

  it("test_ac1_document_type_in_lower_case_is_shown_with_a_capital_first_letter", () => {
    const lower = bundle({ ...PATH_REPORT, type: { text: "pathology report" } });
    expect(citationLabel(lower, cite("DocumentReference/syn-1-path-report", "content[0].attachment.data"))).toBe(
      "Pathology report, 2026-08-20",
    );
  });

  it("test_ac1_test_result_shows_the_test_name_and_date", () => {
    expect(citationLabel(CHART, cite("Observation/syn-1-egfr", "valueCodeableConcept.text"))).toBe(
      "EGFR mutation test, 2026-10-06",
    );
  });

  it.each([
    ["code.text", "Diagnosis"],
    ["stage[0].summary.text", "Stage"],
    ["extension[0].valueCodeableConcept.text", "Histology"],
  ])("test_ac1_diagnosis_field_%s_is_%s", (path, label) => {
    expect(citationLabel(CHART, cite("Condition/syn-1-dx", path))).toBe(label);
  });

  it("test_ac1_drug_order_is_drug_order", () => {
    expect(citationLabel(CHART, cite("MedicationRequest/syn-1-mr-pembrolizumab", "medicationCodeableConcept.text"))).toBe(
      "Drug order",
    );
  });

  it("test_ac1_prior_therapy_is_prior_treatment", () => {
    expect(citationLabel(CHART, cite("MedicationStatement/syn-1-prior-nivolumab", "medicationCodeableConcept.text"))).toBe(
      "Prior treatment",
    );
  });

  it("test_edge_resource_not_in_the_chart_is_patient_chart", () => {
    expect(citationLabel(CHART, cite("Observation/syn-1-not-there", "valueCodeableConcept.text"))).toBe("Patient chart");
  });

  it("test_edge_chart_still_loading_or_failed_is_patient_chart", () => {
    expect(citationLabel(undefined, cite("DocumentReference/syn-1-path-report", "content[0].attachment.data"))).toBe(
      "Patient chart",
    );
  });

  it("test_edge_chart_with_no_entries_is_patient_chart", () => {
    expect(citationLabel({ resourceType: "Bundle" }, cite("Condition/syn-1-dx", "code.text"))).toBe("Patient chart");
  });

  it("test_edge_document_with_no_type_or_date_is_clinical_document", () => {
    const bare = bundle({ resourceType: "DocumentReference", id: "syn-1-note", content: [] });
    expect(citationLabel(bare, cite("DocumentReference/syn-1-note", "content[0].attachment.data"))).toBe("Clinical document");
  });

  it("test_edge_malformed_resource_reference_is_patient_chart", () => {
    expect(citationLabel(CHART, cite("not a reference", "code.text"))).toBe("Patient chart");
    expect(citationLabel(CHART, cite("", ""))).toBe("Patient chart");
  });

  it("test_edge_same_id_under_another_resource_type_is_not_a_match", () => {
    expect(citationLabel(CHART, cite("Observation/syn-1-path-report", "valueCodeableConcept.text"))).toBe("Patient chart");
  });

  it("test_ac1_no_label_contains_a_resource_reference_or_field_path", () => {
    const refs = [
      cite("DocumentReference/syn-1-path-report", "content[0].attachment.data"),
      cite("Observation/syn-1-egfr", "valueCodeableConcept.text"),
      cite("Condition/syn-1-dx", "stage[0].summary.text"),
      cite("MedicationRequest/syn-1-mr-pembrolizumab", "medicationCodeableConcept.text"),
      cite("MedicationStatement/syn-1-prior-nivolumab", "medicationCodeableConcept.text"),
    ];
    for (const c of refs) {
      const label = citationLabel(CHART, c);
      expect(label).not.toContain("/");
      expect(label).not.toContain("syn-1");
      expect(label).not.toMatch(/attachment|valueCodeableConcept|summary\.text|\[0\]/);
    }
  });
});

describe("AC6: patientName shows the chart's official name, without Synthea's digits", () => {
  const patient = (name: unknown) => bundle({ resourceType: "Patient", id: "syn-patient-1", ...(name === undefined ? {} : { name }) });

  it("test_ac6_official_name_with_digit_suffixes_stripped_plus_synthetic", () => {
    const chart = patient([
      { use: "nickname", given: ["Gabe"] },
      { use: "official", family: "Turner526", given: ["Gabriel934"], prefix: ["Mr."] },
    ]);
    expect(patientName(chart)).toBe("Gabriel Turner (synthetic)");
  });

  it("test_ac6_all_given_names_are_kept", () => {
    const chart = patient([{ use: "official", family: "Rivera12", given: ["Ana45", "Lucia7"] }]);
    expect(patientName(chart)).toBe("Ana Lucia Rivera (synthetic)");
  });

  it("test_edge_no_official_name_uses_the_first_name_entry", () => {
    const chart = patient([
      { use: "usual", family: "Okoye301", given: ["Ada88"] },
      { use: "maiden", family: "Other1", given: ["Ada88"] },
    ]);
    expect(patientName(chart)).toBe("Ada Okoye (synthetic)");
  });

  it.each([
    ["no name field", undefined],
    ["an empty name list", []],
  ])("test_edge_patient_with_%s_is_synthetic_patient", (_, name) => {
    expect(patientName(patient(name))).toBe("Synthetic patient");
  });

  it("test_edge_chart_without_a_patient_is_synthetic_patient", () => {
    expect(patientName(bundle(EGFR))).toBe("Synthetic patient");
  });

  it("test_edge_chart_still_loading_or_failed_is_synthetic_patient", () => {
    expect(patientName(undefined)).toBe("Synthetic patient");
  });

  it("test_ac6_name_never_contains_the_patient_id", () => {
    const chart = patient([{ use: "official", family: "Turner526", given: ["Gabriel934"] }]);
    expect(patientName(chart)).not.toContain("syn-patient-1");
  });
});
