// Task 34 AC7: the recorded case fixtures show what the backend can produce today.
// - case-after-drift.json (UHC FOLFIRI + Mvasi, after the demo-5 regimen change) was edited to
//   match a fresh recording (a full re-record also rewrites case IDs and blanks plan names):
//   a Mvasi order is the insurer's preferred product, so it has no preferred-product rules and
//   carries the Task 27 note instead (before, it showed "met by code" PPC-* results).
// - case-avastin.json (G03, demo-3: UHC FOLFOX + brand Avastin) holds the preferred-product rules
//   with their reviewer cautions; the UI's caution tests use it.
import { describe, expect, it } from "vitest";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import avastin from "@/test/fixtures/case-avastin.json";

const MVASI_NOTE = "Mvasi is the insurer's preferred product, so the preferred-product rules don't apply";
const BY_CODE_NOTE = "decided by rule: ordered product is preferred";

describe("AC7: case-after-drift.json is re-recorded", () => {
  const mvasi = afterDrift.drugs.find((d) => d.hcpcs === "Q5107")!;

  it("test_ac7_the_mvasi_drug_has_no_preferred_product_rules", () => {
    expect(mvasi).toBeDefined();
    expect(mvasi.results.filter((r) => r.kind === "product")).toEqual([]);
    expect(mvasi.results.map((r) => r.criterion_id)).not.toContain("PPC-intolerance");
    expect(mvasi.results.map((r) => r.criterion_id)).not.toContain("PPC-attestation");
  });

  it("test_ac7_no_result_anywhere_is_met_by_code", () => {
    const notes = afterDrift.drugs.flatMap((d) => d.results.map((r) => r.verification_note));
    expect(notes).not.toContain(BY_CODE_NOTE);
  });

  it("test_ac7_the_mvasi_drug_carries_the_preferred_product_note_once", () => {
    expect((mvasi.notes as string[]).filter((n) => n === MVASI_NOTE)).toHaveLength(1);
  });

  it("test_ac7_the_mvasi_drug_still_has_its_nccn_stand_in_rule", () => {
    // The NCCN tests keep using this fixture: its DSC-crc result is a stand-in to confirm.
    const dsc = mvasi.results.find((r) => r.criterion_id === "DSC-crc");
    expect(dsc?.status).toBe("met_fda_stand_in");
  });
});

describe("AC7: case-avastin.json is the G03 Avastin case the caution tests use", () => {
  const bev = avastin.drugs.find((d) => d.hcpcs === "J9035")!;

  it("test_ac7_avastin_has_both_preferred_product_rules_with_a_reviewer_caution", () => {
    expect(bev.product).toBe("Avastin");
    const product = bev.results.filter((r) => r.kind === "product");
    expect(product.map((r) => r.criterion_id).sort()).toEqual(["PPC-attestation", "PPC-intolerance"]);
    for (const r of product) expect(r.caution).toBeTruthy();
  });

  it("test_ac7_the_intolerance_rule_cites_policy_page_2_and_one_chart_item", () => {
    const r = bev.results.find((x) => x.criterion_id === "PPC-intolerance")!;
    expect(r.policy_citation?.page).toBe(2);
    expect(r.policy_citation?.document_title).toBeTruthy();
    expect(r.chart_citations).toHaveLength(1);
  });

  it("test_ac7_no_result_is_met_by_code", () => {
    const notes = avastin.drugs.flatMap((d) => d.results.map((r) => r.verification_note));
    expect(notes).not.toContain(BY_CODE_NOTE);
  });
});
