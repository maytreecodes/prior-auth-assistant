// Task 26 AC5: a criterion forced to Unknown by conflicting test results is explained in plain
// words on the case screen, naming the biomarker and never an Observation ID.
import { describe, expect, it } from "vitest";
import { verificationReason } from "@/lib/format";

describe("Task 26 AC5: verificationReason explains a conflict in plain words", () => {
  it("test_ac5_conflicting_egfr_note_says_the_results_disagree", () => {
    expect(verificationReason("conflicting EGFR results in the chart")).toBe(
      "the chart has results for EGFR that disagree",
    );
  });

  it.each([
    ["ALK", "the chart has results for ALK that disagree"],
    ["MMR", "the chart has results for MMR that disagree"],
    ["PD-L1", "the chart has results for PD-L1 that disagree"],
  ])("test_ac5_conflict_note_names_its_biomarker: %s", (marker, plain) => {
    expect(verificationReason(`conflicting ${marker} results in the chart`)).toBe(plain);
  });

  it("test_ac5_conflict_explanation_has_no_observation_id", () => {
    expect(verificationReason("conflicting EGFR results in the chart")).not.toMatch(/Observation\//);
  });

  it("test_edge_other_notes_are_unchanged_by_the_conflict_wording", () => {
    expect(verificationReason("model reported unknown")).toBe("the assistant couldn't decide this rule from the chart");
    expect(verificationReason("policy quote not found in the cited chunks")).toBe(
      "the quoted policy text wasn't found in the policy",
    );
    expect(verificationReason(null)).toBe("the citation couldn't be checked");
  });
});
