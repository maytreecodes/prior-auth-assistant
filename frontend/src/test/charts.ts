// Task 24: a hand-written synthetic chart (GET /cases/{id}/chart) for the recorded demo-1 case.
// Resource IDs match the chart citations in fixtures/case-ready.json; every value is synthetic.
// The Synthea-style digit suffixes on the name are kept, as in the generated patients.
import ready from "./fixtures/case-ready.json";

export const READY_PATIENT_ID = ready.patient_id;
const P = READY_PATIENT_ID;

/** The DocumentReference cited by tests that add a document citation to case-ready. */
export const PATH_REPORT_REF = `DocumentReference/${P}-path-report`;
export const PATH_REPORT_CITATION = {
  resource: PATH_REPORT_REF,
  path: "content[0].attachment.data",
  quote: "Synthetic pathology text: adenocarcinoma, nonsquamous.",
};

function observation(suffix: string, test: string) {
  return {
    resourceType: "Observation",
    id: `${P}-${suffix}`,
    status: "final",
    code: { text: test },
    effectiveDateTime: "2026-10-06",
    valueCodeableConcept: { text: `${test}: not detected (synthetic)` },
  };
}

export function readyChart() {
  return {
    resourceType: "Bundle",
    type: "collection",
    entry: [
      {
        resource: {
          resourceType: "Patient",
          id: P,
          name: [
            { use: "nickname", given: ["Gabe"] },
            { use: "official", family: "Turner526", given: ["Gabriel934"], prefix: ["Mr."] },
          ],
          gender: "male",
          birthDate: "1968-06-21",
        },
      },
      {
        resource: {
          resourceType: "Condition",
          id: `${P}-dx-nsclc`,
          code: { text: "Malignant neoplasm of upper lobe, right bronchus or lung" },
          onsetDateTime: "2026-09-22",
          stage: [{ summary: { text: "Stage IV (metastatic)" } }],
          extension: [{ url: "histology", valueCodeableConcept: { text: "Adenocarcinoma, nonsquamous" } }],
        },
      },
      { resource: observation("egfr", "EGFR mutation test") },
      { resource: observation("alk", "ALK rearrangement test") },
      { resource: observation("ros1", "ROS1 fusion test") },
      { resource: observation("ret", "RET fusion test") },
      {
        resource: {
          resourceType: "MedicationRequest",
          id: `${P}-mr-pemetrexed`,
          status: "active",
          medicationCodeableConcept: { coding: [{ code: "J9305", display: "pemetrexed" }], text: "pemetrexed" },
        },
      },
      {
        resource: {
          resourceType: "DocumentReference",
          id: `${P}-path-report`,
          status: "current",
          type: { text: "pathology report" },
          date: "2026-08-20",
          content: [{ attachment: { contentType: "text/plain", data: btoa(PATH_REPORT_CITATION.quote) } }],
        },
      },
    ],
  };
}
