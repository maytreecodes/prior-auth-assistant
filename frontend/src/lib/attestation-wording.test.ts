// Task 29 AC6: a missing prescriber attestation is explained in plain words on the case screen.
import { describe, expect, it } from "vitest";
import { criterionVerdict, verificationReason } from "@/lib/format";

describe("Task 29 AC6: verificationReason explains a missing attestation in plain words", () => {
  it("test_ac6_attestation_note_says_no_statement_from_the_prescriber_was_found", () => {
    expect(verificationReason("no prescriber attestation found in the chart")).toBe(
      "no statement from the prescriber was found in the chart",
    );
  });

  it("test_ac6_attestation_explanation_is_not_the_generic_fallback", () => {
    expect(verificationReason("no prescriber attestation found in the chart")).not.toBe(
      "the citation couldn't be checked",
    );
  });

  it("test_ac6_product_rule_with_missing_evidence_reads_information_missing", () => {
    expect(criterionVerdict("product", "missing_evidence").label).toBe("Information missing");
  });

  it("test_edge_other_notes_are_unchanged_by_the_attestation_wording", () => {
    expect(verificationReason("conflicting EGFR results in the chart")).toBe(
      "the chart has results for EGFR that disagree",
    );
    expect(verificationReason("model reported unknown")).toBe("the assistant couldn't decide this rule from the chart");
    expect(verificationReason("no chart citation")).toBe("the citation couldn't be checked");
    expect(verificationReason(null)).toBe("the citation couldn't be checked");
  });
});
