// Task 24: plain words for the codes the API returns (case reference, drug role, agent step,
// people's actions, Outbox kind, why a citation wasn't verified, scenario name). Pure functions.
import { describe, expect, it } from "vitest";
import { actionLabel, caseRef, outboxKindLabel, roleLabel, scenarioName, stepLabel, verificationReason } from "@/lib/format";
import scenarios from "@/test/fixtures/scenarios.json";

describe("AC4: caseRef is the case ID without 'case-', in upper case", () => {
  it("test_ac4_case_id_becomes_its_short_reference", () => {
    expect(caseRef("case-2dc9c694be5a")).toBe("2DC9C694BE5A");
  });

  it("test_ac4_seeded_case_id_keeps_its_words", () => {
    expect(caseRef("case-seed-demo-5")).toBe("SEED-DEMO-5");
  });

  it("test_edge_case_id_without_the_prefix_is_the_whole_id_in_upper_case", () => {
    expect(caseRef("2dc9c694be5a")).toBe("2DC9C694BE5A");
    expect(caseRef("nope")).toBe("NOPE");
  });

  it("test_edge_only_a_leading_prefix_is_removed", () => {
    expect(caseRef("showcase-1a")).toBe("SHOWCASE-1A");
  });
});

describe("AC7: roleLabel says what the drug does in the regimen", () => {
  it("test_ac7_target_is_main_drug", () => {
    expect(roleLabel("target")).toBe("main drug");
  });

  it("test_ac7_backbone_is_regimen_partner", () => {
    expect(roleLabel("backbone")).toBe("regimen partner");
  });

  it("test_edge_unknown_role_is_shown_in_words_without_underscores", () => {
    expect(roleLabel("some_other_role")).toMatch(/^some other role$/i);
  });
});

const KNOWN_STEPS = [
  "load_chart",
  "eligibility",
  "split_regimen",
  "pa_requirements",
  "evaluate_criteria",
  "drift_check",
  "draft_doc_request",
  "draft_care_team_note",
];

describe("AC9: stepLabel gives each agent step a plain name", () => {
  it("test_ac9_evaluate_criteria_is_checked_the_policy_rules", () => {
    expect(stepLabel("evaluate_criteria")).toBe("Checked the policy rules");
  });

  it.each(KNOWN_STEPS)("test_ac9_known_step_%s_has_a_plain_name_with_no_underscores", (node) => {
    const label = stepLabel(node);
    expect(label.trim()).not.toBe("");
    expect(label).not.toContain("_");
  });

  it("test_edge_step_name_not_in_the_map_is_readable_words_with_no_underscores", () => {
    expect(stepLabel("mystery_node_x")).toMatch(/^mystery node x$/i);
  });
});

const KNOWN_ACTIONS = [
  "approve_handoff",
  "send_message",
  "nccn_confirmed",
  "resubmit",
  "docs_received",
  "resolve_review",
  "simulate_decision",
];

describe("AC9: actionLabel uses plain verbs for people's actions", () => {
  it("test_ac9_approve_handoff_is_approved_the_hand_off", () => {
    expect(actionLabel("approve_handoff")).toBe("approved the hand-off");
  });

  it("test_ac9_send_message_is_sent_a_message", () => {
    expect(actionLabel("send_message")).toBe("sent a message");
  });

  it.each(KNOWN_ACTIONS)("test_ac9_known_action_%s_has_no_underscores", (action) => {
    const label = actionLabel(action);
    expect(label.trim()).not.toBe("");
    expect(label).not.toContain("_");
  });

  it("test_edge_unknown_action_is_shown_in_words", () => {
    expect(actionLabel("did_something_new")).toMatch(/^did something new$/i);
  });
});

describe("AC8: outboxKindLabel names the message kind", () => {
  it("test_ac8_document_request", () => {
    expect(outboxKindLabel("document_request")).toBe("Document request");
  });

  it("test_ac8_care_team_note", () => {
    expect(outboxKindLabel("care_team_note")).toBe("Care-team note");
  });

  it("test_edge_other_kind_is_shown_in_words", () => {
    expect(outboxKindLabel("drift_alert")).toMatch(/^drift alert$/i);
  });
});

describe("AC7: verificationReason explains why a citation wasn't verified", () => {
  const CHART = "the quoted chart text wasn't found in the patient's chart";
  const POLICY = "the quoted policy text wasn't found in the policy";
  const OTHER = "the citation couldn't be checked";

  it.each([
    "quote not found in Observation/023d1fdc-faa0-dd49-bb75-95de866a3c67-egfr valueCodeableConcept.text",
    "quote not found as the whole value of Condition/023d1fdc-faa0-dd49-bb75-95de866a3c67-dx-nsclc code.text",
  ])("test_ac7_chart_quote_not_found_is_explained_plainly: %s", (note) => {
    expect(verificationReason(note)).toBe(CHART);
  });

  it("test_ac7_policy_quote_not_found_is_explained_plainly", () => {
    expect(verificationReason("policy quote not found in the cited chunks")).toBe(POLICY);
  });

  it.each(["empty chart quote", "careful re-check failed: timeout", "something new from the checker"])(
    "test_ac7_any_other_note_is_the_citation_couldnt_be_checked: %s",
    (note) => {
      expect(verificationReason(note)).toBe(OTHER);
    },
  );

  // Reviewer finding (main-session tests): a result the model left Unknown has no failed citation.
  it.each(["model reported unknown", "the model gave no result"])("test_review_model_unknown_is_not_a_failed_citation: %s", (note) => {
    expect(verificationReason(note)).toBe("the assistant couldn't decide this rule from the chart");
  });

  it.each([
    ['policy exception may apply: "testing was not feasible"', "the policy says a person must check this: testing was not feasible"],
    ["criterion text not found in the chunks of aetna-cpb-0890", "the rule's text wasn't found in the policy"],
    ["FDA label stand-in doesn't support it", "the FDA label doesn't support this use"],
  ])("test_review_other_backend_notes_are_explained: %s", (note, plain) => {
    expect(verificationReason(note)).toBe(plain);
  });

  it("test_review_parse_failure_says_the_answer_couldnt_be_read", () => {
    expect(verificationReason("parse failure")).toBe("the assistant's answer couldn't be read");
  });

  it.each([null, ""])("test_edge_missing_note_is_the_citation_couldnt_be_checked: %s", (note) => {
    expect(verificationReason(note)).toBe(OTHER);
  });
});

describe("AC13: scenarioName names a Simulate EHR order scenario in words", () => {
  it.each([
    ["demo-1", "Demo case 1"],
    ["demo-5", "Demo case 5"],
    ["demo-12", "Demo case 12"],
  ])("test_ac13_demo_scenario_is_demo_case_n: %s", (id, name) => {
    expect(scenarioName(id)).toBe(name);
  });

  it.each([
    ["g14-uhc-mvasi", "Test case G14"],
    ["g6-keytruda-to-qlex", "Test case G6"],
    ["g9-unsupported-payer", "Test case G9"],
    ["g10-unsupported-drug", "Test case G10"],
  ])("test_ac13_golden_scenario_is_test_case_gn: %s", (id, name) => {
    expect(scenarioName(id)).toBe(name);
  });

  it.each([
    ["spare-1", "Spare patient 1"],
    ["spare-2", "Spare patient 2"],
  ])("test_ac13_spare_scenario_is_spare_patient_n: %s", (id, name) => {
    expect(scenarioName(id)).toBe(name);
  });

  it.each([
    ["custom-patient-x", /^custom patient x$/i],
    ["golden-thing", /^golden thing$/i],
    ["demo-x", /^demo x$/i],
    ["spare-", /^spare\s*$/i],
  ])("test_ac13_other_id_is_its_words_without_dashes: %s", (id, name) => {
    expect(scenarioName(id)).toMatch(name);
    expect(scenarioName(id)).not.toContain("-");
  });

  it("test_edge_ac13_every_fixture_scenario_gets_a_name_without_its_id", () => {
    for (const s of scenarios) {
      const name = scenarioName(s.id);
      expect(name).not.toContain(s.id);
      expect(name).not.toContain("-");
    }
  });

  it("test_edge_ac13_empty_id_gives_an_empty_name", () => {
    expect(scenarioName("")).toBe("");
  });
});
