// Task 28: an order with a drug the assistant doesn't support (nivolumab, billing code J9299).
// The case screen lists the unsupported code as a drug named by its billing code, with an unknown
// PA answer, no rules and its plain note; the known drugs keep their PA answers; the header names
// the unsupported drug in plain words, never as a raw list of codes. Built from the recorded
// case-ready fixture (src/test/fixtures); every patient is synthetic.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CaseDetail, CaseDrug } from "@/api/types";
import { copy } from "@/test/api-mock";
import ready from "@/test/fixtures/case-ready.json";
import { renderApp } from "@/test/render";
import { developerReferences, visibleText } from "@/test/visible-text";

const UNSUPPORTED_NOTE = "this drug isn't supported yet, so no PA answer or rules check";
const NOT_CHECKED_NOTE = "not checked: the order includes a drug that isn't supported";

/** The stored row for an unsupported code (Task 28 AC2): no catalog drug, no PA answer. */
function unsupportedRow(id: number, code: string): CaseDrug {
  return {
    id,
    drug_id: null,
    hcpcs: code,
    product: code,
    role: "unsupported",
    pa_required: null,
    pa_basis: null,
    pa_confidence: null,
    pa_citation: null,
    bundle: null,
    outcome: "NEEDS_HUMAN_REVIEW",
    confidence_level: null,
    confidence_score: null,
    confidence_reasons: [],
    notes: [UNSUPPORTED_NOTE],
    policy_id: null,
    unreviewed_criteria: false,
    results: [],
  };
}

/** G10's shape: carboplatin and pemetrexed (no PA) plus J9299, in NEEDS_HUMAN_REVIEW. */
function g10Case(): CaseDetail {
  const base = copy(ready) as unknown as CaseDetail;
  const known = base.drugs.filter((d) => d.hcpcs !== "J9271");
  return {
    ...base,
    id: "case-0000000000t28",
    status: "NEEDS_HUMAN_REVIEW",
    confidence_level: "low",
    confidence_score: 0,
    reasons: [`J9299: ${UNSUPPORTED_NOTE}`],
    unconfirmed_stand_ins: 0,
    drugs: [...known, unsupportedRow(99, "J9299")],
  };
}

/** J9299 + Keytruda (PA needed, with its citation, not checked). */
function mixedCase(): CaseDetail {
  const base = copy(ready) as unknown as CaseDetail;
  const keytruda = base.drugs.find((d) => d.hcpcs === "J9271")!;
  return {
    ...base,
    id: "case-0000000001t28",
    status: "NEEDS_HUMAN_REVIEW",
    confidence_level: "low",
    confidence_score: 0,
    reasons: [`J9299: ${UNSUPPORTED_NOTE}`, `Keytruda: ${NOT_CHECKED_NOTE}`],
    unconfirmed_stand_ins: 0,
    drugs: [
      unsupportedRow(98, "J9299"),
      {
        ...keytruda,
        outcome: "NEEDS_HUMAN_REVIEW",
        confidence_level: null,
        confidence_score: null,
        confidence_reasons: [],
        notes: [NOT_CHECKED_NOTE],
        results: [],
      },
    ],
  };
}

function caseRoutes(body: CaseDetail) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
  };
}

async function drugCard(name: RegExp): Promise<HTMLElement> {
  return screen.findByRole("region", { name });
}

describe("Task 28 AC2: the unsupported code is listed as a drug", () => {
  it("names the drug card by its billing code and shows the plain note", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await drugCard(/J9299/);
    expect(within(card).getByText(UNSUPPORTED_NOTE)).toBeVisible();
    expect(within(card).getByText("Needs human review")).toBeVisible();
  });

  it("shows an unknown PA answer, never 'Yes' or 'No'", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await drugCard(/J9299/);
    expect(within(card).getByText("Does this plan need approval for this drug?")).toBeVisible();
    expect(within(card).getAllByText(/unknown/i).length).toBeGreaterThan(0);
    expect(within(card).queryByText("Yes")).toBeNull();
    expect(within(card).queryByText("No")).toBeNull();
  });

  it("lists no insurer rules for the unsupported drug", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await drugCard(/J9299/);
    expect(within(card).queryByText("The insurer's rules for this drug")).toBeNull();
    expect(within(card).queryAllByRole("listitem")).toHaveLength(0);
  });

  it("shows no 'null' or 'undefined' for the missing drug id or PA answer", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await drugCard(/J9299/);
    expect(visibleText(card)).not.toMatch(/\bnull\b|\bundefined\b|\bNone\b/);
  });
});

describe("Task 28 AC1 and AC3: the known drugs keep their PA answers", () => {
  it("shows carboplatin and pemetrexed as not needing PA", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    for (const name of [/carboplatin/, /pemetrexed/]) {
      const card = await drugCard(name);
      expect(within(card).getByText("No")).toBeInTheDocument();
      expect(within(card).getByText("No PA needed")).toBeInTheDocument();
    }
  });

  it("shows Keytruda as PA needed with its approval-list proof, the 'not checked' note and no rules", async () => {
    const body = mixedCase();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const keytruda = await drugCard(/Keytruda/);
    expect(within(keytruda).getByText("Yes")).toBeInTheDocument();
    expect(within(keytruda).getByRole("button", { name: /show proof: approval list/i })).toBeInTheDocument();
    expect(within(keytruda).getByText(NOT_CHECKED_NOTE)).toBeVisible();
    expect(within(keytruda).queryByText("The insurer's rules for this drug")).toBeNull();
  });
});

describe("Task 28 AC4: case status and plain blockers in the header", () => {
  it("shows Needs human review and names the unsupported drug in plain words", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("J9299");
    expect(screen.getAllByText("Needs human review").length).toBeGreaterThan(0);
    expect(screen.getByText(`J9299: ${UNSUPPORTED_NOTE}`)).toBeVisible();
  });

  it("never shows the old raw list of codes", async () => {
    const body = g10Case();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    await drugCard(/J9299/);
    expect(visibleText()).not.toMatch(/unsupported drug code\(s\)/);
  });

  it("lists one blocker per drug that needs a person, each labelled with its drug", async () => {
    const body = mixedCase();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    expect(await screen.findByText(`J9299: ${UNSUPPORTED_NOTE}`)).toBeVisible();
    expect(screen.getByText(`Keytruda: ${NOT_CHECKED_NOTE}`)).toBeVisible();
  });

  it("offers no hand-off for the case", async () => {
    const body = mixedCase();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    await drugCard(/Keytruda/);
    expect(screen.queryByRole("button", { name: /approve and hand off/i })).toBeNull();
  });

  it("shows no developer references on the case page (Task 24 sweep)", async () => {
    const body = mixedCase();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    await drugCard(/J9299/);
    expect(developerReferences(visibleText())).toEqual([]);
  });
});
