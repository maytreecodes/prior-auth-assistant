// Task 29 AC6: on the case screen, a prescriber-attestation rule with no statement in the chart
// reads "Information missing", never "Doesn't meet", and its reason is in plain words.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import { renderApp } from "@/test/render";

type Case = typeof afterDrift;
type Result = Case["drugs"][number]["results"][number];

const ATTESTATION_LABEL = "Doctor confirms the preferred product won't work";
const NOTE = "no prescriber attestation found in the chart";
const PLAIN = "no statement from the prescriber was found in the chart";

function caseRoutes(body: { id: string; [key: string]: unknown }) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
  };
}

/** A copy of the recorded case whose PPC-attestation result is the Task 29 missing attestation. */
function withMissingAttestation(verified: boolean): Case {
  const body = copy(afterDrift);
  const attest = body.drugs
    .flatMap((d) => d.results as Result[])
    .find((r) => r.criterion_id === "PPC-attestation")!;
  Object.assign(attest, {
    status: "missing_evidence",
    verified,
    structured_evidence: false,
    chart_citations: [],
    reasons: "Synthetic reason: no statement from the prescriber is in the chart.",
    verification_note: NOTE,
    plain_label: ATTESTATION_LABEL,
  });
  return body;
}

async function findCard(text: string): Promise<HTMLElement> {
  await screen.findAllByText(text, { exact: false });
  const card = screen.getAllByRole("listitem").find((li) => li.textContent?.includes(text));
  if (!card) throw new Error(`no criterion card containing ${text}`);
  return card;
}

describe("Task 29 AC6: a missing attestation on the case screen", () => {
  it("test_ac6_attestation_card_shows_information_missing_not_doesnt_meet", async () => {
    const body = withMissingAttestation(true);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(ATTESTATION_LABEL);
    expect(within(card).getByText("Information missing")).toBeVisible();
    expect(within(card).queryByText("Doesn't meet")).not.toBeInTheDocument();
  });

  it("test_ac6_when_the_reason_is_shown_it_is_the_plain_wording_not_the_raw_note", async () => {
    const body = withMissingAttestation(false);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(ATTESTATION_LABEL);
    expect(within(card).getByText(new RegExp(PLAIN))).toBeVisible();
    expect(within(card).queryByText(/the citation couldn't be checked/)).not.toBeInTheDocument();
  });
});
