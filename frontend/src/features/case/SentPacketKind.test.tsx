// Task 34 AC4: the Sent packet tab names each sent rule's verdict by its kind. GET /cases/{id}/packets
// now adds `kind` ("criterion" | "exclusion" | "product") to every packet criterion, from the
// criteria files. When a rule's result is no longer on the case (re-checked later), the tab uses the
// packet's `kind`, so an exclusion that didn't apply reads "Doesn't apply", not "Doesn't meet".
// With no `kind` (its criteria file is gone), the tab keeps its ordinary wording, as before.
//
// GET /cases/{id}/packets is mocked with fixtures/packets-resubmitted.json (demo-1, recorded from
// the API); the case is case-ready.json, handed off. Synthetic patients only.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import { readyChart } from "@/test/charts";
import ready from "@/test/fixtures/case-ready.json";
import packetsFixture from "@/test/fixtures/packets-resubmitted.json";
import { renderApp } from "@/test/render";
import { visibleText } from "@/test/visible-text";

type Packets = typeof packetsFixture;

const CASE_ID = ready.id;
const EXCLUSION = "I.B";
const RETIRED_QUOTE = "Synthetic exclusion wording: disease progressed on a prior synthetic therapy";

/** case-ready, handed off; `withoutExclusion` drops I.B's result, as a later re-check would. */
function submittedCase(withoutExclusion: boolean) {
  const body = { ...copy(ready), status: "SUBMITTED" };
  if (withoutExclusion) {
    const keytruda = body.drugs.find((d) => d.hcpcs === "J9271")!;
    keytruda.results = keytruda.results.filter((r) => r.criterion_id !== EXCLUSION);
  }
  return body;
}

/** The packets with I.B's `kind` set (or removed, for `undefined`) and a recognisable quote. */
function packetsWith(kind: string | undefined, status = "not_met"): Packets {
  const packets = copy(packetsFixture);
  for (const sent of packets) {
    const keytruda = sent.packet.drugs.find((d) => d.hcpcs === "J9271")!;
    const rule = keytruda.criteria.find((c) => c.criterion_id === EXCLUSION)! as Record<string, unknown>;
    if (kind === undefined) delete rule.kind;
    else rule.kind = kind;
    rule.status = status;
    Object.assign(rule.policy_citation as object, { quote: RETIRED_QUOTE });
  }
  return packets;
}

async function newestKeytruda(packets: Packets, withoutExclusion = true): Promise<string> {
  renderApp(`#/cases/${CASE_ID}`, {
    [`GET /cases/${CASE_ID}`]: submittedCase(withoutExclusion),
    [`GET /cases/${CASE_ID}/outbox`]: [],
    [`GET /cases/${CASE_ID}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${CASE_ID}`]: [],
    [`GET /cases/${CASE_ID}/chart`]: readyChart(),
    [`GET /cases/${CASE_ID}/packets`]: packets,
  });
  await userEvent.click(await screen.findByRole("tab", { name: "Sent packet" }));
  const panel = screen.getByRole("tabpanel");
  const [newest] = await within(panel).findAllByRole("article");
  return visibleText(within(newest!).getByRole("region", { name: /Keytruda/i }));
}

const count = (text: string, phrase: string) => text.split(phrase).length - 1;

describe("AC4: a sent rule no longer on the case is worded by the packet's kind", () => {
  it("test_ac4_an_unmet_exclusion_no_longer_on_the_case_reads_doesnt_apply", async () => {
    const text = await newestKeytruda(packetsWith("exclusion"));
    expect(text).toContain(RETIRED_QUOTE); // the premise: the rule has no case result to name it
    expect(count(text, "Doesn't apply")).toBe(1);
    expect(text).not.toContain("Doesn't meet");
  });

  it("test_ac4_a_met_exclusion_no_longer_on_the_case_reads_rules_this_out", async () => {
    const text = await newestKeytruda(packetsWith("exclusion", "met"));
    expect(count(text, "Rules this out")).toBe(1);
    // The three criteria still on the case meet; the exclusion is not a fourth "Meets the rule".
    expect(count(text, "Meets the rule")).toBe(3);
  });

  it("test_ac4_a_product_rule_no_longer_on_the_case_keeps_the_ordinary_wording", async () => {
    const text = await newestKeytruda(packetsWith("product"));
    expect(count(text, "Doesn't meet")).toBe(1);
    expect(text).not.toContain("Doesn't apply");
  });

  it("test_ac4_the_case_result_still_decides_the_wording_when_the_rule_is_on_the_case", async () => {
    // The case's own I.B result is an exclusion; it wins over whatever the packet says.
    const text = await newestKeytruda(packetsWith("criterion"), false);
    expect(count(text, "Doesn't apply")).toBe(1);
    expect(text).not.toContain("Doesn't meet");
  });
});

describe("AC4 edge: a packet criterion with no kind", () => {
  it("test_edge_no_kind_and_no_case_result_falls_back_to_ordinary_wording_as_today", async () => {
    const text = await newestKeytruda(packetsWith(undefined));
    expect(text).toContain(RETIRED_QUOTE);
    expect(count(text, "Doesn't meet")).toBe(1);
    expect(text).not.toContain("Doesn't apply");
  });

  it("test_edge_an_unknown_kind_value_falls_back_to_ordinary_wording", async () => {
    const text = await newestKeytruda(packetsWith("synthetic-unknown-kind"));
    expect(count(text, "Doesn't meet")).toBe(1);
    expect(text).not.toContain("Doesn't apply");
  });
});
