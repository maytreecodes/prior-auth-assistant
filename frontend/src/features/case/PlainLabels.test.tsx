// Task 24: no developer references outside the developer tabs (Order & chart, Logs). The case page
// speaks in plain words: chart labels, policy titles, the case name and reference, the plan and
// patient names, plain roles, verdicts, Outbox and Audit trail. Fixtures are recorded from the API
// (src/test/fixtures); the chart is hand-written and synthetic (src/test/charts.ts).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { CriterionResult } from "@/api/types";
import { STUCK_AFTER_MS } from "@/config";
import { copy, reply, type Routes } from "@/test/api-mock";
import { PATH_REPORT_CITATION, PATH_REPORT_REF, READY_PATIENT_ID, readyChart } from "@/test/charts";
import auditReady from "@/test/fixtures/audit-ready.json";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import needsDocs from "@/test/fixtures/case-needs-docs.json";
import ready from "@/test/fixtures/case-ready.json";
import outboxDocs from "@/test/fixtures/outbox-needs-docs.json";
import scenarios from "@/test/fixtures/scenarios.json";
import { renderApp } from "@/test/render";
import { developerReferences, visibleText } from "@/test/visible-text";

type Case = typeof ready | typeof needsDocs | typeof afterDrift;
type Result = CriterionResult;

const EMPTY_AUDIT = { transitions: [], steps: [], human_actions: [] };
const CPB_TITLE = "Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex)";
const PA_LIST_TITLE = "Aetna participating provider precertification list";

function routes(body: { id: string; [key: string]: unknown }, extra: Routes = {}): Routes {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: EMPTY_AUDIT,
    [`GET /logs?case_id=${body.id}`]: [],
    [`GET /cases/${body.id}/chart`]: reply(404, { detail: "patient chart not found" }),
    ...extra,
  };
}

/** case-ready, with its chart, a cited pathology report and register-like version strings (the
 * recorded ones come from the test retriever and repeat the document ID, which real ones don't). */
function readyCase() {
  const c = copy(ready);
  for (const d of c.drugs)
    for (const r of d.results) if (r.policy_citation) r.policy_citation.version = "Last review 10/27/2026";
  result(c, "II.U.1-stage").chart_citations.push(PATH_REPORT_CITATION);
  return c;
}

function readyRoutes(body: { id: string; [key: string]: unknown } = readyCase(), extra: Routes = {}): Routes {
  return routes(body, { [`GET /cases/${body.id}/chart`]: readyChart(), ...extra });
}

function result<T extends Case>(body: T, criterionId: string): Result {
  return body.drugs.flatMap((d) => d.results as Result[]).find((r) => r.criterion_id === criterionId)!;
}

/** Elements whose own text is exactly `text` (no child element carries all of it). */
function exactly(text: string): (content: string, el: Element | null) => boolean {
  return (_content, el) =>
    !!el &&
    el.textContent?.replace(/\s+/g, " ").trim() === text &&
    Array.from(el.children).every((child) => child.textContent?.replace(/\s+/g, " ").trim() !== text);
}

async function openAllProofs() {
  await screen.findByRole("region", { name: /Keytruda/ });
  for (const button of screen.queryAllByRole("button", { name: /show proof/i })) await userEvent.click(button);
}

const chartLists = () => screen.getAllByRole("list", { name: "Chart evidence" });
const chartEvidenceText = () => chartLists().map((l) => visibleText(l)).join(" ");

// ---- AC1: chart evidence labels

describe("AC1: chart citations show a plain label, the raw reference only as a tooltip", () => {
  it("test_ac1_chart_evidence_shows_document_test_and_diagnosis_labels", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await openAllProofs();
    expect(await screen.findByText(/Pathology report, 2026-08-20/)).toBeVisible();
    expect(screen.getByText(/EGFR mutation test, 2026-10-06/)).toBeVisible();
    expect(screen.getByText(/ALK rearrangement test, 2026-10-06/)).toBeVisible();
    expect(screen.getByText(/ROS1 fusion test, 2026-10-06/)).toBeVisible();
    expect(screen.getByText(/RET fusion test, 2026-10-06/)).toBeVisible();
    const text = chartEvidenceText();
    expect(text).toMatch(/\bStage\b/);
    expect(text).toMatch(/\bHistology\b/);
    expect(text).toMatch(/\bDrug order\b/);
  });

  it("test_ac1_no_resource_reference_or_field_path_is_visible_in_chart_evidence", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await openAllProofs();
    await screen.findByText(/EGFR mutation test, 2026-10-06/);
    const text = chartEvidenceText();
    expect(text).not.toMatch(/(DocumentReference|Observation|Condition|MedicationRequest)\//);
    expect(text).not.toMatch(/attachment\.data|valueCodeableConcept|summary\.text|medicationCodeableConcept/);
    expect(text).not.toContain(READY_PATIENT_ID);
  });

  it("test_ac1_raw_resource_and_path_stay_reachable_as_a_tooltip", async () => {
    const body = readyCase();
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await openAllProofs();
    await screen.findByText(/EGFR mutation test, 2026-10-06/);
    const titles = chartLists().flatMap((l) => Array.from(l.querySelectorAll("[title]")).map((el) => el.getAttribute("title")!));
    const cited = body.drugs.flatMap((d) => d.results.flatMap((r) => r.chart_citations));
    expect(cited.length).toBeGreaterThan(0);
    for (const c of cited) {
      expect(
        titles.some((t) => t.includes(c.resource) && t.includes(c.path)),
        `tooltip for ${c.resource} · ${c.path}`,
      ).toBe(true);
    }
    expect(titles.some((t) => t.includes(PATH_REPORT_REF) && t.includes("attachment.data"))).toBe(true);
  });

  it("test_edge_chart_citation_whose_resource_isnt_in_the_chart_is_patient_chart", async () => {
    const body = readyCase();
    const stage = result(body, "II.U.1-stage");
    stage.chart_citations = [{ ...stage.chart_citations[0]!, resource: `Condition/${READY_PATIENT_ID}-not-in-chart` }];
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await openAllProofs();
    await screen.findByText(/EGFR mutation test, 2026-10-06/); // the chart has loaded
    const stageList = chartLists().find((l) => l.textContent?.includes(stage.chart_citations[0]!.quote))!;
    expect(visibleText(stageList)).toMatch(/Patient chart/);
    expect(visibleText(stageList)).not.toMatch(/not-in-chart|Condition\//);
  });

  it("test_edge_chart_fails_to_load_labels_fall_back_and_the_page_still_renders", async () => {
    renderApp(`#/cases/${ready.id}`, routes(readyCase())); // chart → 404
    expect(await screen.findByRole("region", { name: /Keytruda/ })).toBeInTheDocument();
    await openAllProofs();
    await waitFor(() => expect(chartEvidenceText()).toMatch(/Patient chart/));
    const text = chartEvidenceText();
    expect(text).not.toMatch(/(DocumentReference|Observation|Condition|MedicationRequest)\//);
    expect(text).not.toMatch(/attachment\.data|valueCodeableConcept/);
    expect(screen.getByRole("button", { name: /approve and hand off/i })).toBeInTheDocument();
  });
});

// ---- AC2: policy document title

describe("AC2: proofs name the policy document by its title, never its ID", () => {
  it("test_ac2_pa_needed_proof_shows_the_pa_list_title", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    const keytruda = await screen.findByRole("region", { name: /Keytruda/ });
    await userEvent.click(within(keytruda).getByRole("button", { name: /show proof: approval list/i }));
    expect(within(keytruda).getByText(PA_LIST_TITLE, { exact: false })).toBeVisible();
    expect(visibleText(keytruda)).not.toContain("aetna-precert-list");
  });

  it("test_ac2_rule_proof_shows_the_policy_title", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    const item = await screen.findByRole("listitem", { name: /II\.U\.1-stage/ });
    await userEvent.click(within(item).getByRole("button", { name: /show proof/i }));
    expect(within(item).getByText(CPB_TITLE, { exact: false })).toBeVisible();
    expect(visibleText(item)).not.toContain("aetna-cpb-0890");
  });

  it.each([
    ["null", null],
    ["missing", undefined],
  ])("test_ac2_unknown_title_(%s)_shows_insurer_document", async (_, title) => {
    const body = readyCase();
    const keytrudaDrug = body.drugs.find((d) => d.product === "Keytruda")!;
    Object.assign(keytrudaDrug.pa_citation!, { document_title: title });
    for (const r of keytrudaDrug.results) if (r.policy_citation) Object.assign(r.policy_citation, { document_title: title });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    const keytruda = await screen.findByRole("region", { name: /Keytruda/ });
    for (const button of within(keytruda).getAllByRole("button", { name: /show proof/i })) await userEvent.click(button);
    expect(within(keytruda).getAllByText(/Insurer document/).length).toBeGreaterThanOrEqual(2);
    const text = visibleText(keytruda);
    expect(text).not.toContain("aetna-precert-list");
    expect(text).not.toContain("aetna-cpb-0890");
  });
});

// ---- AC3: no rule IDs on screen

/** The hand-off blockers: list items in the Next step panel that start with a product name. */
function blockers(product: string): string[] {
  return screen
    .getAllByRole("listitem")
    .map((li) => li.textContent?.replace(/\s+/g, " ").trim() ?? "")
    .filter((t) => t.startsWith(`${product}: `));
}

const RAW_STATUS = /met_fda_stand_in|missing_evidence|not_met|\bmissing evidence\b|\bmet fda stand in\b|\(unknown\)|\(met\)/;

describe("AC3: no criterion IDs or raw statuses on screen", () => {
  it("test_ac3_the_rule_id_line_is_removed_from_the_proof", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await openAllProofs();
    const text = visibleText();
    expect(text).not.toMatch(/\brule II\.U\.1/);
    expect(text).not.toContain("II.U.1-stage");
    expect(text).not.toContain("II.U.1-drivers");
  });

  it("test_ac3_blocker_names_the_rule_by_its_plain_label_and_verdict_words", async () => {
    const body = readyCase();
    Object.assign(result(body, "II.U.1-drivers"), {
      status: "missing_evidence",
      plain_label: "No EGFR, ALK, ROS1 or RET driver",
    });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(screen.getByRole("button", { name: /approve and hand off/i })).toBeDisabled();
    expect(blockers("Keytruda").some((b) => b.includes("Keytruda: No EGFR, ALK, ROS1 or RET driver: Information missing"))).toBe(
      true,
    );
  });

  it("test_ac3_applying_exclusion_blocker_uses_the_exclusion_verdict_words", async () => {
    const body = readyCase();
    const exclusion = result(body, "I.B");
    Object.assign(exclusion, { status: "met" });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(blockers("Keytruda").some((b) => b.includes(`Keytruda: ${exclusion.plain_label}: Rules this out`))).toBe(true);
  });

  it("test_ac3_blockers_never_show_a_criterion_id_or_a_raw_status", async () => {
    const body = readyCase();
    Object.assign(result(body, "II.U.1-stage"), { status: "missing_evidence" });
    Object.assign(result(body, "II.U.1-drivers"), { status: "unknown", verified: false });
    Object.assign(result(body, "II.U.1.c"), { status: "not_met" });
    Object.assign(result(body, "I.B"), { status: "met" });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    const lines = blockers("Keytruda");
    expect(lines.length).toBeGreaterThanOrEqual(4);
    for (const line of lines) {
      for (const r of body.drugs.flatMap((d) => d.results)) expect(line).not.toContain(r.criterion_id);
      expect(line).not.toMatch(RAW_STATUS);
      expect(line).not.toContain("_");
    }
  });

  it("test_ac3_rule_without_a_plain_label_is_named_by_its_text", async () => {
    const body = readyCase();
    const stage = result(body, "II.U.1-stage");
    Object.assign(stage, { status: "missing_evidence", plain_label: null });
    expect(stage.criterion_text.length).toBeLessThanOrEqual(80);
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(blockers("Keytruda").some((b) => b.includes(`Keytruda: ${stage.criterion_text}: Information missing`))).toBe(true);
  });

  it("test_edge_long_criterion_text_in_a_blocker_is_cut_to_80_characters_with_an_ellipsis", async () => {
    const body = readyCase();
    const exclusion = result(body, "I.B");
    Object.assign(exclusion, { status: "met", plain_label: null });
    const text = exclusion.criterion_text;
    expect(text.length).toBeGreaterThan(80);
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    const line = blockers("Keytruda").find((b) => b.endsWith("Rules this out") || b.endsWith("Rules this out."));
    expect(line, "a blocker for the applying exclusion").toBeDefined();
    const named = line!.replace(/^Keytruda: /, "").replace(/: Rules this out\.?$/, "");
    expect(named.endsWith("…")).toBe(true);
    const shortened = named.slice(0, -1).trimEnd();
    expect(text.startsWith(shortened)).toBe(true);
    expect(shortened.length).toBeGreaterThanOrEqual(70);
    expect(named.length).toBeLessThanOrEqual(81);
    expect(line).not.toContain(text);
  });
});

// ---- AC4: case name and reference

describe("AC4: a case is named by its drugs and plan, with a short reference", () => {
  it("test_ac4_title_is_products_and_plan_name", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("carboplatin, pemetrexed, Keytruda · Aetna Commercial");
  });

  it("test_ac4_reference_is_ref_plus_the_id_without_case_in_upper_case", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(screen.getAllByText(exactly("Ref 2DC9C694BE5A")).length).toBeGreaterThan(0);
    expect(visibleText()).not.toContain(ready.id);
  });

  it("test_ac4_regimen_change_link_reads_open_the_new_case", async () => {
    const g6 = scenarios.find((s) => s.id === "g6-keytruda-to-qlex")!;
    const approved = { ...readyCase(), status: "APPROVED", patient_id: g6.patient_id };
    renderApp(`#/cases/${ready.id}`, {
      ...readyRoutes(approved),
      "POST /simulation/regimen-change": reply(202, { case_id: "case-0a1b2c3d4e5f", duplicate: false, event: {} }),
    });
    await userEvent.click(await screen.findByRole("button", { name: /simulate regimen change/i }));
    const link = await screen.findByRole("link", { name: "Open the new case" });
    expect(link).toHaveAttribute("href", "#/cases/case-0a1b2c3d4e5f");
    expect(visibleText()).not.toContain("case-0a1b2c3d4e5f");
  });
});

// ---- AC5 and AC6: plan name and patient name in the header

/** The value shown next to a header fact's label. */
function fact(label: string): HTMLElement {
  return screen.getByText(label, { selector: "dt" }).nextElementSibling as HTMLElement;
}

describe("AC5: the header shows the plan by its registry name", () => {
  it("test_ac5_plan_shows_its_name", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(fact("Plan")).toHaveTextContent("Aetna Commercial");
    expect(visibleText()).not.toContain("aetna-commercial");
  });

  it("test_edge_unknown_plan_shows_its_id", async () => {
    const body = Object.assign(readyCase(), { plan_name: null });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(fact("Plan")).toHaveTextContent("aetna-commercial");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("aetna-commercial");
  });

  it("test_edge_null_plan_shows_a_dash", async () => {
    const body = Object.assign(readyCase(), { plan_name: null, plan_id: null });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(fact("Plan")).toHaveTextContent(/^—$/);
    expect(screen.getByRole("heading", { level: 1 })).not.toHaveTextContent(/null|undefined/);
  });
});

describe("AC6: the header shows the patient's synthetic name, never the patient ID", () => {
  it("test_ac6_header_shows_the_official_name_without_digits_plus_synthetic", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    expect(await screen.findByText("Gabriel Turner (synthetic)")).toBeVisible();
    expect(visibleText()).not.toContain(READY_PATIENT_ID);
  });

  it("test_edge_chart_fails_header_shows_synthetic_patient_and_the_page_still_renders", async () => {
    renderApp(`#/cases/${ready.id}`, routes(readyCase(), { [`GET /cases/${ready.id}/chart`]: reply(500, { detail: "boom" }) }));
    expect(await screen.findByRole("region", { name: /Keytruda/ })).toBeInTheDocument();
    expect(screen.getByText("Synthetic patient")).toBeVisible();
    expect(visibleText()).not.toContain(READY_PATIENT_ID);
  });

  it("test_edge_patient_with_no_name_shows_synthetic_patient", async () => {
    const chart = readyChart();
    delete (chart.entry[0]!.resource as Record<string, unknown>)["name"];
    renderApp(`#/cases/${ready.id}`, readyRoutes(readyCase(), { [`GET /cases/${ready.id}/chart`]: chart }));
    await screen.findByRole("region", { name: /Keytruda/ });
    await waitFor(() => expect(screen.getByText("Synthetic patient")).toBeVisible());
  });
});

// ---- AC7: drug roles and verification notes

describe("AC7: plain drug roles and plain reasons a citation wasn't verified", () => {
  it("test_ac7_target_shows_main_drug_and_backbone_shows_regimen_partner", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    const keytruda = await screen.findByRole("region", { name: /Keytruda/ });
    const carboplatin = screen.getByRole("region", { name: /carboplatin/ });
    expect(within(keytruda).getByText("main drug")).toBeVisible();
    expect(within(carboplatin).getByText("regimen partner")).toBeVisible();
    expect(visibleText(keytruda)).not.toMatch(/\btarget\b/);
    expect(visibleText(carboplatin)).not.toMatch(/\bbackbone\b/);
  });

  it.each([
    ["policy quote not found in the cited chunks", "the quoted policy text wasn't found in the policy"],
    [
      `quote not found in Condition/${READY_PATIENT_ID}-dx-nsclc stage[0].summary.text`,
      "the quoted chart text wasn't found in the patient's chart",
    ],
    ["empty chart quote", "the citation couldn't be checked"],
  ])("test_ac7_why_not_verified_is_plain_with_the_raw_note_in_a_tooltip: %s", async (note, plain) => {
    const body = readyCase();
    Object.assign(result(body, "II.U.1-stage"), { verified: false, status: "unknown", verification_note: note });
    renderApp(`#/cases/${ready.id}`, readyRoutes(body));
    const item = await screen.findByRole("listitem", { name: /II\.U\.1-stage/ });
    expect(within(item).getByText(new RegExp(plain.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))).toBeVisible();
    expect(visibleText(item)).not.toContain(note);
    const titled = Array.from(item.querySelectorAll("[title]")).map((el) => el.getAttribute("title"));
    expect(titled.some((t) => t?.includes(note))).toBe(true);
  });
});

// ---- AC8: Outbox

const SENT = {
  ...outboxDocs[0]!,
  id: 7,
  status: "sent",
  sent_by: "sam-coordinator",
  sent_at: "2026-11-30T12:00:00+00:00",
};
const CARE_TEAM_NOTE = {
  ...outboxDocs[0]!,
  id: 8,
  kind: "care_team_note",
  recipient: "care_team",
  subject: "Criteria not met",
  body: "Synthetic reasons and alternatives.",
};

describe("AC8: the Outbox speaks plainly", () => {
  it("test_ac8_draft_document_request_shows_kind_status_and_simulated_send", async () => {
    renderApp(`#/cases/${needsDocs.id}`, routes(needsDocs, { [`GET /cases/${needsDocs.id}/outbox`]: outboxDocs }));
    const panel = await screen.findByRole("tabpanel");
    await within(panel).findByText("MSI result needed");
    expect(within(panel).getByText("Document request")).toBeVisible();
    expect(within(panel).getByText("Draft")).toBeVisible();
    expect(within(panel).getByRole("button", { name: "Send (simulated)" })).toBeEnabled();
    expect(visibleText(panel)).not.toMatch(/document_request|notification port|\bdraft\b/);
  });

  it("test_ac8_care_team_note_kind", async () => {
    renderApp(`#/cases/${needsDocs.id}`, routes(needsDocs, { [`GET /cases/${needsDocs.id}/outbox`]: [CARE_TEAM_NOTE] }));
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByText("Care-team note")).toBeVisible();
    expect(visibleText(panel)).not.toContain("care_team_note");
  });

  it("test_edge_other_message_kind_is_shown_in_words", async () => {
    const alert = { ...CARE_TEAM_NOTE, id: 9, kind: "drift_alert", recipient: "coordinator" };
    renderApp(`#/cases/${needsDocs.id}`, routes(needsDocs, { [`GET /cases/${needsDocs.id}/outbox`]: [alert] }));
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByText(/^drift alert$/i)).toBeVisible();
    expect(visibleText(panel)).not.toContain("drift_alert");
  });

  it("test_ac8_sent_message_shows_sent_and_the_sender_by_name", async () => {
    renderApp(`#/cases/${needsDocs.id}`, routes(needsDocs, { [`GET /cases/${needsDocs.id}/outbox`]: [SENT] }));
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByText("Sent")).toBeVisible();
    await waitFor(() => expect(visibleText(panel)).toContain("Sam Rivera"));
    expect(visibleText(panel)).not.toContain("sam-coordinator");
    expect(within(panel).queryByRole("button", { name: /send/i })).not.toBeInTheDocument();
  });
});

// ---- AC9: Audit trail

const HUMAN_ACTIONS = [
  { actor: "maitri", action: "approve_handoff", details: { reference: "CMM-MOCK-1" }, at: "2026-11-30T12:00:00+00:00" },
  { actor: "sam-coordinator", action: "send_message", details: { outbox_id: 1 }, at: "2026-11-30T12:05:00+00:00" },
];
const AUDIT = {
  ...copy(auditReady),
  transitions: [
    ...copy(auditReady).transitions,
    { from_status: "READY_FOR_REVIEW", to_status: "SUBMITTED", actor: "maitri", reason: "approved", at: "2026-11-30T12:00:00+00:00" },
  ],
  human_actions: HUMAN_ACTIONS,
};

async function openAudit(audit: unknown = AUDIT): Promise<HTMLElement> {
  renderApp(`#/cases/${ready.id}`, readyRoutes(readyCase(), { [`GET /cases/${ready.id}/audit`]: audit }));
  await userEvent.click(await screen.findByRole("tab", { name: /audit trail/i }));
  const panel = await screen.findByRole("tabpanel");
  await within(panel).findByText(/Checked the policy rules/);
  return panel;
}

function stepItem(panel: HTMLElement, label: string): HTMLElement {
  return within(panel).getByText(label).closest("li") as HTMLElement;
}

describe("AC9: the Audit trail is plain, with the raw details folded", () => {
  it("test_ac9_status_changes_use_status_words", async () => {
    const panel = await openAudit();
    const text = visibleText(panel);
    expect(text).toMatch(/New → Checking/);
    expect(text).toMatch(/Checking → Ready for review/);
    expect(text).not.toMatch(/CHECKING|READY_FOR_REVIEW →|→ READY_FOR_REVIEW|NEW →/);
  });

  it("test_ac9_status_change_actor_shows_by_name_and_assistant_for_agent", async () => {
    const panel = await openAudit();
    const text = visibleText(panel);
    expect(text).toMatch(/Assistant/);
    expect(text).toMatch(/Maitri/);
    expect(text).not.toMatch(/\bagent\b/);
    expect(text).not.toMatch(/\bmaitri\b/);
  });

  it("test_ac9_peoples_actions_use_plain_verbs_and_names", async () => {
    const panel = await openAudit();
    await waitFor(() => expect(visibleText(panel)).toMatch(/Sam Rivera\s+sent a message/));
    const text = visibleText(panel);
    expect(text).toMatch(/Maitri\s+approved the hand-off/);
    expect(text).not.toMatch(/approve_handoff|send_message|approve handoff|sam-coordinator/);
  });

  it("test_ac9_agent_steps_have_plain_names", async () => {
    const panel = await openAudit();
    expect(within(panel).getByText("Checked the policy rules")).toBeVisible();
    const text = visibleText(panel);
    for (const s of auditReady.steps.filter((step) => step.node.includes("_"))) expect(text).not.toContain(s.node);
  });

  it("test_edge_unknown_step_name_is_shown_in_words", async () => {
    const audit = { ...AUDIT, steps: [...AUDIT.steps, { ...copy(auditReady.steps[0]!), node: "mystery_node_x" }] };
    const panel = await openAudit(audit);
    expect(within(panel).getByText(/^mystery node x$/i)).toBeVisible();
    expect(visibleText(panel)).not.toContain("mystery_node_x");
  });

  it("test_ac9_prompt_model_timing_inputs_output_and_chunks_are_folded_under_technical_details", async () => {
    const panel = await openAudit();
    const llm = auditReady.steps.find((s) => s.node === "evaluate_criteria")!;
    expect(llm.retrieved_chunk_ids.length).toBeGreaterThan(0);
    const item = stepItem(panel, "Checked the policy rules");
    const folded = visibleText(item);
    expect(folded).not.toMatch(/criterion_eval/);
    expect(folded).not.toContain(llm.model!);
    expect(folded).not.toMatch(/\b\d+ ms\b/);
    expect(folded).not.toContain(String(llm.retrieved_chunk_ids[0]));
    expect(folded).not.toMatch(/Inputs and output/);

    await userEvent.click(within(item).getByText(/technical details/i));
    await waitFor(() => expect(visibleText(item)).toMatch(/criterion_eval/));
    const open = visibleText(item);
    expect(open).toMatch(/\bv3\b/);
    expect(open).toContain(llm.model!);
    expect(open).toContain(String(llm.retrieved_chunk_ids[0]));
  });
});

// ---- AC10: no developer instructions

describe("AC10: no commands, script paths, 'worker', 'v1' or golden-case names in the UI", () => {
  it("test_ac10_next_step_panel_doesnt_say_v1", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes());
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(screen.getByRole("button", { name: /approve and hand off/i })).toBeInTheDocument();
    expect(visibleText()).not.toMatch(/\bv1\b/);
  });

  it("test_ac10_new_case_says_background_service_not_worker", async () => {
    const fresh = { ...readyCase(), status: "NEW", drugs: [], updated_at: new Date().toISOString() };
    renderApp(`#/cases/${ready.id}`, readyRoutes(fresh));
    const panel = await screen.findByRole("region", { name: /progress/i });
    await waitFor(() => expect(panel).toHaveTextContent(/background service/i));
    expect(visibleText()).not.toMatch(/\bworker\b/i);
  });

  it("test_ac10_stuck_notice_has_no_command_or_path", async () => {
    const stuck = {
      ...readyCase(),
      status: "CHECKING",
      drugs: [],
      updated_at: new Date(Date.now() - STUCK_AFTER_MS - 60_000).toISOString(),
    };
    renderApp(`#/cases/${ready.id}`, readyRoutes(stuck));
    const panel = await screen.findByRole("region", { name: /progress/i });
    await waitFor(() => expect(panel).toHaveTextContent(/may be stuck/i));
    expect(panel).toHaveTextContent(/background service/i);
    const text = visibleText();
    expect(text).not.toMatch(/uv run|app\.worker|backend\/|python/);
    expect(text).not.toMatch(/\bworker\b/i);
  });
});

// ---- Edge: the developer-text sweep (Order & chart and Logs tabs closed)

async function expectNoDeveloperText() {
  const found = developerReferences(visibleText());
  expect(found, found.join("; ")).toEqual([]);
}

describe("edge: no developer text on the case page outside the developer tabs", () => {
  it("test_edge_ready_case_with_every_proof_open_and_the_outbox_tab_shows_no_developer_text", async () => {
    renderApp(`#/cases/${ready.id}`, readyRoutes(readyCase(), { [`GET /cases/${ready.id}/audit`]: auditReady }));
    await screen.findByText("Gabriel Turner (synthetic)");
    await openAllProofs();
    await screen.findByText(/EGFR mutation test, 2026-10-06/);
    await expectNoDeveloperText();
  });

  it("test_edge_ready_case_with_the_audit_trail_tab_open_shows_no_developer_text", async () => {
    const panel = await openAudit(auditReady);
    await screen.findByText("Gabriel Turner (synthetic)");
    await openAllProofs();
    expect(panel).toBeInTheDocument();
    await expectNoDeveloperText();
  });

  it("test_edge_needs_docs_case_with_its_draft_shows_no_developer_text_even_without_a_chart", async () => {
    const body = copy(needsDocs);
    for (const d of body.drugs)
      for (const r of d.results) if (r.policy_citation) r.policy_citation.version = "Last review 10/27/2026";
    renderApp(`#/cases/${needsDocs.id}`, routes(body, { [`GET /cases/${needsDocs.id}/outbox`]: outboxDocs }));
    await screen.findByText("MSI result needed");
    await openAllProofs();
    await expectNoDeveloperText();
  });

  it("test_edge_uhc_case_after_drift_shows_no_developer_text", async () => {
    const body = copy(afterDrift);
    for (const d of body.drugs)
      for (const r of d.results) if (r.policy_citation) r.policy_citation.version = "Version 2026D0030AR";
    renderApp(`#/cases/${afterDrift.id}`, routes(body));
    await screen.findByRole("region", { name: /Mvasi/ });
    for (const button of screen.queryAllByRole("button", { name: /show proof/i })) await userEvent.click(button);
    await expectNoDeveloperText();
  });
});
