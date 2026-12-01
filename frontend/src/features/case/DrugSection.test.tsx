// Task 21: the plain-language drug section. Plain verdict and name at a glance, proof folded
// under "Show proof", fail-safe warnings never folded away.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import avastin from "@/test/fixtures/case-avastin.json";
import ready from "@/test/fixtures/case-ready.json";
import { renderApp } from "@/test/render";

type Case = typeof ready | typeof afterDrift | typeof avastin;
type Result = Case["drugs"][number]["results"][number];

// Synthetic plain names for the test; the real ones come from config/criteria-labels.yaml.
const LABELS: Record<string, string> = {
  "II.U.1-stage": "Cancer is advanced or has spread",
  "II.U.1-drivers": "No targetable gene changes",
  "II.U.1.c": "Given with pemetrexed and a platinum drug",
  "I.B": "Cancer grew on a previous immunotherapy",
  "PPC-intolerance": "Can't take the preferred product",
  "PPC-attestation": "Doctor confirms the preferred product won't work",
  "DSC-crc": "An approved use for colorectal cancer",
};

function caseRoutes(body: { id: string; [key: string]: unknown }, extra = {}) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
    ...extra,
  };
}

/** A copy of a recorded case with `plain_label` set on every result (null where not listed). */
function labelled<T extends Case>(body: T, labels: Record<string, string | null> = LABELS): T {
  const c = copy(body);
  for (const d of c.drugs) for (const r of d.results) Object.assign(r, { plain_label: labels[r.criterion_id] ?? null });
  return c;
}

function result(body: Case, criterionId: string): Result {
  return body.drugs.flatMap((d) => d.results as Result[]).find((r) => r.criterion_id === criterionId)!;
}

/** The criterion card (outermost list item) whose text includes `text`. */
async function findCard(text: string): Promise<HTMLElement> {
  await screen.findAllByText(text, { exact: false });
  const card = screen.getAllByRole("listitem").find((li) => li.textContent?.includes(text));
  if (!card) throw new Error(`no criterion card containing ${text}`);
  return card;
}

const proofToggle = (container: HTMLElement) => within(container).getByRole("button", { name: /show proof/i });

/** Folded content is either not rendered or not visible. */
function expectFolded(container: HTMLElement, text: string | RegExp) {
  for (const el of within(container).queryAllByText(text)) expect(el).not.toBeVisible();
}

/** `text` is on screen: found at least once, and every match is visible. */
function expectShown(container: HTMLElement, text: string) {
  const found = within(container).getAllByText(text, { exact: false });
  for (const el of found) expect(el).toBeVisible();
}

async function openProof(container: HTMLElement): Promise<HTMLElement> {
  const toggle = proofToggle(container);
  await userEvent.click(toggle);
  await waitFor(() => expect(toggle).toHaveAttribute("aria-expanded", "true"));
  return toggle;
}

// ---- AC2: card at a glance

describe("AC2: each criterion card shows a plain verdict, the plain name and the reasons", () => {
  it("shows the plain verdict and the plain name instead of the old status word", async () => {
    const body = labelled(ready);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(within(card).getByText(LABELS["II.U.1-stage"]!)).toBeVisible();
    expect(within(card).getByText("Meets the rule")).toBeVisible();
    expect(within(card).queryByText("Met")).not.toBeInTheDocument();
  });

  it.each([
    ["met", "Meets the rule"],
    ["met_fda_stand_in", "Meets: check NCCN"],
    ["not_met", "Doesn't meet"],
    ["missing_evidence", "Information missing"],
    ["unknown", "A person needs to check"],
  ])("says %s as '%s'", async (status, verdict) => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), { status });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(within(card).getByText(verdict)).toBeVisible();
  });

  it("shows the policy's own wording when there is no plain label, never an invented name", async () => {
    const body = labelled(ready, { ...LABELS, "II.U.1-stage": null });
    const stage = result(body, "II.U.1-stage");
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(stage.criterion_text);
    // The card's name (first in reading order) is the policy wording, visible with proof folded.
    expect(within(card).getAllByText(stage.criterion_text)[0]).toBeVisible();
    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    expect(within(card).getByText("Meets the rule")).toBeVisible();
    for (const other of Object.values(LABELS)) expect(within(card).queryByText(other)).not.toBeInTheDocument();
  });

  it("shows the agent's reasons as 'Why: …'", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), { reasons: "Synthetic reason: the chart records stage IV." });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(within(card).getByText(/Why: Synthetic reason: the chart records stage IV\./)).toBeVisible();
  });

  it("shows no 'Why' line when reasons is null", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), { reasons: null });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(within(card).queryByText(/Why:/)).not.toBeInTheDocument();
  });

  it("keeps the reviewer's note visible with the proof folded", async () => {
    const body = labelled(avastin);
    const withCaution = result(body, "PPC-intolerance");
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["PPC-intolerance"]!);
    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    expect(within(card).getByText(/reviewer's note/i)).toBeVisible();
    expectShown(card, withCaution.caution!);
  });
});

// ---- AC3: proof folded

describe("AC3: the citation, the policy's wording and the chart evidence sit under Show proof", () => {
  it("folds the proof by default and shows all of it when opened", async () => {
    const body = labelled(avastin);
    const r = result(body, "PPC-intolerance");
    const p = r.policy_citation!;
    const chart = r.chart_citations[0]!;
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["PPC-intolerance"]!);

    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    expectFolded(card, p.document_title);
    expectFolded(card, p.section!);
    expectFolded(card, p.version!);
    expectFolded(card, new RegExp(`as of ${p.as_of}`));
    expectFolded(card, r.criterion_text);
    expectFolded(card, chart.quote);

    await openProof(card);
    // Task 24 AC2: the cited document shows by its title, never its ID.
    expectShown(card, p.document_title);
    expect(within(card).queryByText(p.document_id)).not.toBeInTheDocument();
    expectShown(card, p.section!);
    expect(within(card).getByText(/p\. 2\b/)).toBeVisible();
    expectShown(card, p.version!);
    expect(within(card).getByText(new RegExp(`as of ${p.as_of}`))).toBeVisible();
    expectShown(card, r.criterion_text);
    expectShown(card, chart.quote);
  });

  it("names what is inside: 'Show proof: policy p. 2, 1 chart item'", async () => {
    const body = labelled(avastin);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["PPC-intolerance"]!);
    expect(proofToggle(card)).toHaveAccessibleName(/show proof.*policy p\. 2.*\b1 chart item\b(?!s)/i);
  });

  it("counts several chart items", async () => {
    const body = labelled(ready);
    const n = result(body, "II.U.1-drivers").chart_citations.length;
    expect(n).toBeGreaterThan(1);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-drivers"]!);
    expect(proofToggle(card)).toHaveAccessibleName(new RegExp(`show proof.*\\b${n} chart items\\b`, "i"));
  });

  it("says 'policy only' when there are no chart citations", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), { chart_citations: [] });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    const toggle = proofToggle(card);
    expect(toggle).toHaveAccessibleName(/show proof.*policy only/i);
    expect(toggle).not.toHaveAccessibleName(/chart item/i);
  });
});

// ---- AC4: fail-safe warnings stay visible

describe("AC4: fail-safe warnings are never folded away", () => {
  it("shows 'Citation not verified' while the proof is folded", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), { verified: false, status: "unknown" });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    expect(within(card).getByText(/citation not verified/i)).toBeVisible();
  });

  it("shows the no-policy-citation warning outside the toggle, with no policy proof inside", async () => {
    const body = labelled(ready);
    const stage = result(body, "II.U.1-stage");
    const documentId = stage.policy_citation!.document_id;
    const section = stage.policy_citation!.section!;
    Object.assign(stage, { policy_citation: null, status: "unknown" });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    const warning = /No policy citation, so this can't count as met/;

    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    expect(within(card).getByText(warning)).toBeVisible();
    expect(proofToggle(card)).not.toHaveAccessibleName(/policy p\.|policy only/i);

    await openProof(card);
    expect(within(card).getAllByText(warning)).toHaveLength(1); // not repeated inside the proof
    expect(within(card).queryByText(documentId, { exact: false })).not.toBeInTheDocument();
    expect(within(card).queryByText(section, { exact: false })).not.toBeInTheDocument();
    expectShown(card, stage.chart_citations[0]!.quote);
  });
});

// ---- AC5: PA-needed block

/** The drug's own PA-list "Show proof" toggle: the one that isn't inside a criterion card. */
function paProofToggle(region: HTMLElement): HTMLElement {
  const toggles = within(region)
    .getAllByRole("button", { name: /show proof/i })
    .filter((b) => !b.closest("li"));
  expect(toggles).toHaveLength(1);
  return toggles[0]!;
}

describe("AC5: the PA-needed block asks the question in plain words", () => {
  it("reads 'Does this plan need approval for this drug? Yes' and folds the PA-list citation", async () => {
    const body = labelled(ready);
    const pa = body.drugs.find((d) => d.product === "Keytruda")!.pa_citation!;
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const keytruda = await screen.findByRole("region", { name: /Keytruda/ });
    expect(within(keytruda).getByText(/Does this plan need approval for this drug\?/)).toBeVisible();
    expect(within(keytruda).getByText("Yes")).toBeVisible();
    expect(within(keytruda).queryByText("PA needed?")).not.toBeInTheDocument();

    const toggle = paProofToggle(keytruda);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expectFolded(keytruda, /PD1\/PDL1 drugs \(precertification required/);
    expectFolded(keytruda, pa.section);

    await userEvent.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-expanded", "true"));
    expect(within(keytruda).getByText(/PD1\/PDL1 drugs \(precertification required/)).toBeVisible();
    // Task 24 AC2: the PA list shows by its title, never its ID.
    expectShown(keytruda, pa.document_title);
    expect(within(keytruda).queryByText(pa.document_id, { exact: false })).not.toBeInTheDocument();
    expect(within(keytruda).getByText(/p\. 31/)).toBeVisible();
  });

  it("reads 'No' for a drug off the PA list, with the list's note under Show proof", async () => {
    const body = labelled(ready);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const carboplatin = await screen.findByRole("region", { name: /carboplatin/ });
    expect(within(carboplatin).getByText(/Does this plan need approval for this drug\?/)).toBeVisible();
    expect(within(carboplatin).getByText("No")).toBeVisible();
    const toggle = paProofToggle(carboplatin);
    expectFolded(carboplatin, /Not on the Aetna precertification list/);
    await userEvent.click(toggle);
    expect(await within(carboplatin).findByText(/Not on the Aetna precertification list/)).toBeVisible();
  });

  it("reads 'Unknown' when the PA answer is unknown", async () => {
    const body = labelled(ready);
    Object.assign(body.drugs.find((d) => d.drug_id === "carboplatin")!, { pa_required: null });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const carboplatin = await screen.findByRole("region", { name: /carboplatin/ });
    expect(within(carboplatin).getByText(/Does this plan need approval for this drug\?/)).toBeVisible();
    expect(within(carboplatin).getByText("Unknown")).toBeVisible();
  });
});

// ---- AC6: NCCN box

describe("AC6: the NCCN box explains the stand-in in plain words and still works", () => {
  it("explains that the insurer's paid guide (NCCN) can't be accessed, so FDA-approved uses were checked", async () => {
    const body = labelled(afterDrift);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["DSC-crc"]!);
    expect(within(card).getByText("Meets: check NCCN")).toBeVisible();
    const note = within(card).getByText(/FDA-approved uses/i);
    expect(note).toBeVisible();
    expect(note).toHaveTextContent(/NCCN/);
    expect(note).toHaveTextContent(/paid/i);
    expect(note).toHaveTextContent(/guide/i);
    expect(note).toHaveTextContent(/can['’]t access/i);
    expect(note).toHaveTextContent(/before approval/i);
    expect(within(card).queryByText(/Compendium/)).not.toBeInTheDocument();
  });

  it("keeps the NCCN checkbox outside the folded proof, and ticking it saves the confirmation", async () => {
    const body = labelled(afterDrift);
    const standIn = result(body, "DSC-crc");
    const { calls } = renderApp(
      `#/cases/${body.id}`,
      caseRoutes(body, { [`POST /cases/${body.id}/nccn-confirmations`]: { status: "confirmed" } }),
    );
    const card = await findCard(LABELS["DSC-crc"]!);
    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    const box = within(card).getByRole("checkbox", { name: /confirmed in NCCN/i });
    expect(box).toBeVisible();
    await userEvent.click(box);
    await waitFor(() => expect(calls.some((c) => c.path === `/cases/${body.id}/nccn-confirmations`)).toBe(true));
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ result_id: standIn.id });
    expect(post?.headers["x-acting-user"]).toBe("maitri");
  });
});

// ---- Added after review (Task 21 AC2 and AC4 follow-ups; written by main-session Claude)

describe("AC2: exclusion cards say whether the exclusion rules the drug out", () => {
  it("shows an applying exclusion as a red 'Rules this out', never 'Meets the rule'", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "I.B"), { status: "met" });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["I.B"]!);
    const verdict = within(card).getByText("Rules this out");
    expect(verdict).toBeVisible();
    expect(verdict.className).toMatch(/text-red/);
    expect(within(card).queryByText("Meets the rule")).not.toBeInTheDocument();
    expect(within(card).getByText("not-covered rule")).toBeVisible();
  });

  it("shows an exclusion that doesn't apply as a green 'Doesn't apply', never 'Doesn't meet'", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "I.B"), { status: "not_met" });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["I.B"]!);
    const verdict = within(card).getByText("Doesn't apply");
    expect(verdict).toBeVisible();
    expect(verdict.className).toMatch(/text-emerald/);
    expect(within(card).queryByText("Doesn't meet")).not.toBeInTheDocument();
  });

  it("doesn't warn 'can't count as met' on an exclusion that doesn't apply and has no policy citation", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "I.B"), { status: "not_met", policy_citation: null, chart_citations: [] });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["I.B"]!);
    expect(within(card).getByText("Doesn't apply")).toBeVisible();
    expect(within(card).queryByText(/can't count as met/)).not.toBeInTheDocument();
  });
});

describe("AC4: the reason a citation failed is never folded away", () => {
  it("shows the verification note next to 'citation not verified' while the proof is folded", async () => {
    const body = labelled(ready);
    Object.assign(result(body, "II.U.1-stage"), {
      verified: false,
      status: "unknown",
      verification_note: "policy quote not found in the cited chunks",
    });
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const card = await findCard(LABELS["II.U.1-stage"]!);
    expect(proofToggle(card)).toHaveAttribute("aria-expanded", "false");
    // Task 24 AC7: a plain reason on screen; the raw note stays reachable as a tooltip.
    expect(within(card).getByText(/the quoted policy text wasn't found in the policy/)).toBeVisible();
    expect(card.querySelector('[title*="policy quote not found in the cited chunks"]')).not.toBeNull();
  });
});
