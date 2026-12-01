// Task 33 AC2: a criterion left Unknown because the model couldn't be reached (a timeout or
// provider failure) is explained as that, not as an unreadable answer.
import { describe, expect, it } from "vitest";
import { verificationReason } from "@/lib/format";

describe("Task 33 AC2: verificationReason explains an unreachable model in plain words", () => {
  it("test_ac2_unreachable_note_says_the_assistant_couldnt_reach_the_ai_model", () => {
    expect(verificationReason("the model couldn't be reached")).toBe(
      "the assistant couldn't reach the AI model",
    );
  });

  it("test_ac2_unreachable_note_is_not_shown_as_an_unchecked_citation", () => {
    expect(verificationReason("the model couldn't be reached")).not.toBe("the citation couldn't be checked");
  });

  it("test_ac2_parse_failure_keeps_its_own_wording", () => {
    expect(verificationReason("parse failure")).toBe("the assistant's answer couldn't be read");
  });

  it("test_ac2_other_notes_are_unchanged", () => {
    expect(verificationReason("the model gave no result")).toBe("the assistant couldn't decide this rule from the chart");
    expect(verificationReason(null)).toBe("the citation couldn't be checked");
  });
});
