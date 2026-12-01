// Task 25: the "Sent packet" tab shows exactly what went to CoverMyMeds (mock), in plain words, and
// the Order & chart tab gets the raw packet JSON. GET /cases/{id}/packets is mocked with
// fixtures/packets-resubmitted.json (recorded from the API: demo-1 handed off, pended by the
// simulated insurer, then resubmitted; newest first). The chart is hand-written and synthetic.
//
// Interfaces these tests define:
// - a tab named "Sent packet" on the case page, beside Outbox and Audit trail
// - inside its panel, one <article> per sent packet, newest first
// - inside a card, one region (e.g. <section aria-labelledby>) per drug, named by its product
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { when } from "@/lib/format";
import { copy, reply, type Routes } from "@/test/api-mock";
import { PATH_REPORT_CITATION, readyChart } from "@/test/charts";
import ready from "@/test/fixtures/case-ready.json";
import packetsFixture from "@/test/fixtures/packets-resubmitted.json";
import { renderApp } from "@/test/render";
import { developerReferences, visibleText } from "@/test/visible-text";

type Packets = typeof packetsFixture;

const CASE_ID = ready.id;
const EMPTY_AUDIT = { transitions: [], steps: [], human_actions: [] };
const CPB_TITLE = "Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex)";
const MORE = "Attached the pathology addendum the insurer asked for.";
const [RESUBMISSION, FIRST] = packetsFixture;
const PATIENT_ID = FIRST!.packet.patient.patient_id;
const PACKET_CASE_ID = FIRST!.packet.case_id;
const STAGE_LABEL = "Lung cancer is advanced, has come back, or has spread";

const ORDER = {
  event_id: "evt-demo-1",
  kind: "order",
  patient_id: ready.patient_id,
  ordered_on: "2026-11-28",
  drugs: [
    { hcpcs: "J9045", dose: "AUC 5 IV day 1 every 3 weeks", product_name: "carboplatin" },
    { hcpcs: "J9305", dose: "500 mg/m2 IV day 1 every 3 weeks", product_name: "pemetrexed" },
    { hcpcs: "J9271", dose: "200 mg IV day 1 every 3 weeks", product_name: "Keytruda" },
  ],
  replaces_case_id: null,
};

/** case-ready, now handed off (the packets say so). */
function submittedCase() {
  return { ...copy(ready), status: "SUBMITTED" };
}

function routes(packets: unknown = packetsFixture, extra: Routes = {}): Routes {
  return {
    [`GET /cases/${CASE_ID}`]: submittedCase(),
    [`GET /cases/${CASE_ID}/outbox`]: [],
    [`GET /cases/${CASE_ID}/audit`]: EMPTY_AUDIT,
    [`GET /logs?case_id=${CASE_ID}`]: [],
    [`GET /cases/${CASE_ID}/chart`]: readyChart(),
    [`GET /cases/${CASE_ID}/order`]: ORDER,
    [`GET /cases/${CASE_ID}/packets`]: packets,
    ...extra,
  };
}

/** Open the case page and its "Sent packet" tab; returns the open tab panel. */
async function openSentPacket(packets: unknown = packetsFixture, extra: Routes = {}): Promise<HTMLElement> {
  renderApp(`#/cases/${CASE_ID}`, routes(packets, extra));
  await userEvent.click(await screen.findByRole("tab", { name: "Sent packet" }));
  return screen.getByRole("tabpanel");
}

/** The packet cards in the open tab, in screen order. */
async function cards(panel: HTMLElement): Promise<HTMLElement[]> {
  return within(panel).findAllByRole("article");
}

function drug(card: HTMLElement, product: string): HTMLElement {
  return within(card).getByRole("region", { name: new RegExp(product, "i") });
}

/** A packet criterion by drug code and criterion ID, for tests that change a copy. */
function criterion(packets: Packets, index: number, hcpcs: string, criterionId: string) {
  const d = packets[index]!.packet.drugs.find((x) => x.hcpcs === hcpcs)!;
  return d.criteria.find((c) => c.criterion_id === criterionId)!;
}

const count = (text: string, phrase: string) => text.split(phrase).length - 1;

// ---- AC2: the tab ---------------------------------------------------------------------

describe("AC2: a Sent packet tab beside Outbox and Audit trail", () => {
  it("test_ac2_case_page_has_a_sent_packet_tab_beside_outbox_and_audit_trail", async () => {
    renderApp(`#/cases/${CASE_ID}`, routes());
    await screen.findByRole("tab", { name: "Sent packet" });
    const names = screen.getAllByRole("tab").map((t) => t.textContent?.trim());
    const at = names.indexOf("Sent packet");
    const neighbours = [names[at - 1], names[at + 1]];
    expect(names).toContain("Outbox");
    expect(names).toContain("Audit trail");
    expect(neighbours.some((n) => n === "Outbox" || n === "Audit trail")).toBe(true);
  });

  it("test_ac2_no_packet_yet_says_nothing_sent_yet_and_explains_when_it_appears", async () => {
    const panel = await openSentPacket([]);
    expect(await within(panel).findByText(/Nothing sent yet/)).toBeVisible();
    expect(within(panel).getByText(/Approve and hand off/)).toBeVisible();
    expect(within(panel).queryAllByRole("article")).toHaveLength(0);
  });
});

// ---- AC3: one card per packet, newest first -------------------------------------------

describe("AC3: one card per packet, newest first", () => {
  it("test_ac3_one_card_per_packet_newest_first_with_the_covermymeds_reference", async () => {
    const panel = await openSentPacket();
    const [newest, oldest, ...rest] = await cards(panel);
    expect(rest).toHaveLength(0);
    expect(within(newest!).getByText(RESUBMISSION!.reference, { exact: false })).toBeVisible();
    expect(within(oldest!).getByText(FIRST!.reference, { exact: false })).toBeVisible();
    expect(visibleText(newest!)).not.toContain(FIRST!.reference);
  });

  it("test_ac3_card_shows_who_sent_it_by_name_and_when", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    await waitFor(() => expect(visibleText(newest!)).toContain("Maitri"));
    expect(visibleText(newest!)).toContain(when(RESUBMISSION!.submitted_at));
  });

  it("test_ac3_sender_is_shown_by_name_never_by_user_id", async () => {
    const packets = copy(packetsFixture);
    packets[0]!.submitted_by = "sam-coordinator";
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    await waitFor(() => expect(visibleText(newest!)).toContain("Sam Rivera"));
    expect(visibleText(panel)).not.toContain("sam-coordinator");
  });

  it("test_ac3_waiting_for_the_insurers_decision_until_it_decides", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    expect(within(newest!).getByText(/Waiting for the insurer's decision/)).toBeVisible();
  });

  it("test_edge_the_insurers_decision_is_shown_on_the_packet_it_belongs_to", async () => {
    const panel = await openSentPacket();
    const [newest, oldest] = await cards(panel);
    expect(within(oldest!).getByText(/Pended by insurer/)).toBeVisible();
    expect(visibleText(newest!)).not.toMatch(/Pended by insurer/);
    expect(visibleText(oldest!)).not.toMatch(/Waiting for the insurer's decision/);
  });

  it.each([
    ["APPROVED", "Approved by insurer"],
    ["DENIED", "Denied by insurer"],
    ["PENDED", "Pended by insurer"],
  ])("test_ac3_decision_%s_shows_in_plain_words", async (decision, words) => {
    const packets = copy(packetsFixture);
    Object.assign(packets[0]!, { decision, decided_at: "2026-11-29T13:00:00+00:00" });
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    expect(within(newest!).getByText(new RegExp(words))).toBeVisible();
    expect(visibleText(newest!)).not.toMatch(/Waiting for the insurer's decision/);
    expect(visibleText(newest!)).not.toContain(decision);
  });

  it("test_ac3_first_hand_off_and_resubmission_with_its_additional_information", async () => {
    const panel = await openSentPacket();
    const [newest, oldest] = await cards(panel);
    expect(within(newest!).getByText(/Resubmission/)).toBeVisible();
    expect(within(newest!).getByText(MORE, { exact: false })).toBeVisible();
    expect(within(oldest!).getByText(/First hand-off/)).toBeVisible();
    expect(visibleText(oldest!)).not.toMatch(/Resubmission/);
    expect(visibleText(oldest!)).not.toContain(MORE);
  });

  it("test_edge_a_single_first_hand_off_shows_one_card", async () => {
    const panel = await openSentPacket([FIRST]);
    const [only, ...rest] = await cards(panel);
    expect(rest).toHaveLength(0);
    expect(within(only!).getByText(/First hand-off/)).toBeVisible();
    expect(within(only!).getByText(/Pended by insurer/)).toBeVisible();
  });
});

// ---- AC4: what was sent, in plain words -----------------------------------------------

describe("AC4: what was sent, in plain words", () => {
  it("test_ac4_plan_by_name_and_member_id", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    const text = visibleText(newest!);
    expect(text).toContain("Aetna Commercial");
    expect(text).toContain("SYN-AET-0001");
    expect(text).not.toContain("aetna-commercial");
  });

  it("test_ac4_diagnoses_with_icd10_code_and_name", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    const text = visibleText(newest!);
    expect(text).toContain("C34.11");
    expect(text).toContain("Malignant neoplasm of upper lobe, right bronchus or lung");
  });

  it("test_ac4_each_drug_with_product_billing_code_dose_and_pa_needed", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    const keytruda = visibleText(drug(newest!, "Keytruda"));
    expect(keytruda).toContain("J9271");
    expect(keytruda).toContain("200 mg IV day 1 every 3 weeks");
    expect(keytruda).toMatch(/\bPA needed\b/);
    expect(keytruda).not.toMatch(/PA not needed/);
    const pemetrexed = visibleText(drug(newest!, "pemetrexed"));
    expect(pemetrexed).toContain("J9305");
    expect(pemetrexed).toContain("500 mg/m2 IV day 1 every 3 weeks");
  });

  it("test_edge_a_regimen_partner_is_listed_with_pa_not_needed_and_no_rules", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    const carboplatin = drug(newest!, "carboplatin");
    const text = visibleText(carboplatin);
    expect(text).toContain("J9045");
    expect(text).toContain("AUC 5 IV day 1 every 3 weeks");
    expect(text).toMatch(/PA not needed/);
    expect(text).not.toMatch(/Meets the rule|Doesn't apply|Doesn't meet|Information missing|Rules this out/);
    expect(text).not.toContain(CPB_TITLE);
  });

  it("test_edge_a_drug_with_an_undecided_pa_answer_is_never_shown_as_pa_not_needed", async () => {
    const packets = copy(packetsFixture);
    const carboplatin = packets[0]!.packet.drugs.find((d) => d.hcpcs === "J9045")!;
    Object.assign(carboplatin, { pa_required: null });
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    const text = visibleText(drug(newest!, "carboplatin"));
    expect(text).toContain("PA need unknown");
    expect(text).not.toMatch(/PA not needed|\bPA needed\b/);
  });

  it("test_ac4_each_rule_shows_its_plain_name_and_verdict_words_matched_to_the_case_results", async () => {
    const panel = await openSentPacket();
    const [newest] = await cards(panel);
    const keytruda = drug(newest!, "Keytruda");
    const text = visibleText(keytruda);
    const keytrudaResults = ready.drugs.find((d) => d.hcpcs === "J9271")!.results;
    for (const r of keytrudaResults) if (r.plain_label) expect(text).toContain(r.plain_label);
    expect(text).toContain(STAGE_LABEL);
    expect(count(text, "Meets the rule")).toBe(3); // II.U.1-stage, II.U.1-drivers, II.U.1.c
    expect(count(text, "Doesn't apply")).toBe(1); // I.B: an exclusion, verified as not applying
    expect(text).not.toMatch(/\bmet_fda_stand_in\b|\bnot_met\b|\(met\)/);
  });

  it("test_ac4_each_rule_shows_the_policy_title_section_and_page", async () => {
    const packets = copy(packetsFixture);
    criterion(packets, 0, "J9271", "II.U.1-stage").policy_citation.page = 12 as never;
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    const text = visibleText(drug(newest!, "Keytruda"));
    expect(text).toContain(CPB_TITLE);
    expect(text).toContain("Pembrolizumab (Keytruda) > Criteria for Initial Approval, II.U.1");
    expect(text).toMatch(/\bpage 12\b|\bp\. ?12\b/i);
  });

  it("test_ac4_each_chart_quote_shows_with_its_chart_label", async () => {
    const packets = copy(packetsFixture);
    criterion(packets, 0, "J9271", "II.U.1-stage").chart_citations.push(PATH_REPORT_CITATION);
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    const keytruda = drug(newest!, "Keytruda");
    await waitFor(() => expect(visibleText(keytruda)).toContain("EGFR mutation test, 2026-10-06"));
    const text = visibleText(keytruda);
    expect(text).toContain("EGFR mutation not detected (exon 19 deletion and exon 21 L858R negative)");
    expect(text).toContain("Stage IV (metastatic)");
    expect(text).toMatch(/\bStage\b/);
    expect(text).toMatch(/\bHistology\b/);
    expect(text).toMatch(/\bDrug order\b/);
    expect(text).toContain("Pathology report, 2026-08-20");
    expect(text).toContain(PATH_REPORT_CITATION.quote);
  });

  it("test_ac4_no_internal_ids_are_visible_in_the_tab", async () => {
    const packets = copy(packetsFixture);
    criterion(packets, 0, "J9271", "II.U.1-stage").chart_citations.push(PATH_REPORT_CITATION);
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    await waitFor(() => expect(visibleText(newest!)).toContain("EGFR mutation test, 2026-10-06"));
    const text = visibleText(panel);
    expect(text).not.toContain(PATIENT_ID);
    expect(text).not.toContain(PACKET_CASE_ID);
    expect(text).not.toMatch(/aetna-cpb-0890|aetna-precert-list/);
    expect(text).not.toMatch(/#chunk-/);
    expect(text).not.toMatch(/II\.U\.1-stage|II\.U\.1-drivers/);
    expect(text).not.toMatch(/(Condition|Observation|MedicationRequest|DocumentReference)\//);
    expect(text).not.toMatch(/attachment\.data|valueCodeableConcept|stage\[0\]|summary\.text|medicationCodeableConcept/);
  });

  it.each([
    ["null", null],
    ["missing", undefined],
  ])("test_edge_document_title_%s_shows_insurer_document", async (_, title) => {
    const packets = copy(packetsFixture);
    const keytrudaDrug = packets[0]!.packet.drugs.find((d) => d.hcpcs === "J9271")!;
    Object.assign(keytrudaDrug.pa_citation, { document_title: title });
    for (const c of keytrudaDrug.criteria) Object.assign(c.policy_citation, { document_title: title });
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    const keytruda = drug(newest!, "Keytruda");
    expect(within(keytruda).getAllByText(/Insurer document/).length).toBeGreaterThanOrEqual(1);
    const text = visibleText(keytruda);
    expect(text).not.toContain(CPB_TITLE);
    expect(text).not.toMatch(/aetna-cpb-0890|aetna-precert-list/);
  });

  it("test_edge_a_packet_rule_with_no_matching_case_result_is_named_by_its_policy_text", async () => {
    const packets = copy(packetsFixture);
    const retired = criterion(packets, 0, "J9271", "II.U.1-stage");
    retired.criterion_id = "II.U.9-retired";
    retired.policy_citation.quote = "Synthetic retired rule: member has a documented synthetic finding";
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    const text = visibleText(drug(newest!, "Keytruda"));
    expect(text).toContain("Synthetic retired rule: member has a documented synthetic finding");
    expect(text).not.toContain("II.U.9-retired");
    expect(text).not.toContain(STAGE_LABEL); // not matched to another rule's name
  });

  it("test_edge_chart_fails_to_load_labels_fall_back_to_patient_chart_and_the_tab_renders", async () => {
    const panel = await openSentPacket(packetsFixture, {
      [`GET /cases/${CASE_ID}/chart`]: reply(404, { detail: "patient chart not found" }),
    });
    const [newest, oldest] = await cards(panel);
    expect(oldest).toBeDefined();
    const keytruda = drug(newest!, "Keytruda");
    await waitFor(() => expect(visibleText(keytruda)).toMatch(/Patient chart/));
    const text = visibleText(keytruda);
    expect(text).toContain("EGFR mutation not detected (exon 19 deletion and exon 21 L858R negative)");
    expect(text).not.toMatch(/(Condition|Observation|MedicationRequest)\//);
    expect(text).not.toContain(PATIENT_ID);
  });

  it("test_edge_packets_fail_to_load_the_tab_shows_an_error_not_a_blank", async () => {
    const panel = await openSentPacket(reply(404, { detail: "case not found" }));
    expect(await within(panel).findByRole("alert")).toBeVisible();
    expect(within(panel).queryAllByRole("article")).toHaveLength(0);
    expect(visibleText(panel)).not.toMatch(/Nothing sent yet/);
  });

  it("test_edge_developer_text_sweep_finds_nothing_with_the_tab_open", async () => {
    const packets = copy(packetsFixture);
    criterion(packets, 0, "J9271", "II.U.1-stage").chart_citations.push(PATH_REPORT_CITATION);
    const panel = await openSentPacket(packets);
    const [newest] = await cards(panel);
    await waitFor(() => expect(visibleText(newest!)).toContain("Maitri"));
    await waitFor(() => expect(visibleText(newest!)).toContain("EGFR mutation test, 2026-10-06"));
    expect(developerReferences(visibleText())).toEqual([]);
  });
});

// ---- AC5: raw JSON in the Order & chart tab ---------------------------------------------

/** Open the case page and its "Order & chart" tab; returns the open tab panel. */
async function openOrderChart(packets: unknown): Promise<HTMLElement> {
  renderApp(`#/cases/${CASE_ID}`, routes(packets));
  await userEvent.click(await screen.findByRole("tab", { name: "Order & chart" }));
  const panel = screen.getByRole("tabpanel");
  await within(panel).findByRole("region", { name: /simulated ehr order/i });
  return panel;
}

const packetBlocks = (panel: HTMLElement) =>
  Array.from(panel.querySelectorAll("pre")).filter((pre) => pre.textContent?.includes('"drugs"'));

describe("AC5: the Order & chart tab shows the raw packet JSON", () => {
  it("test_ac5_one_raw_json_block_per_packet_when_packets_exist", async () => {
    const panel = await openOrderChart(packetsFixture);
    expect(await within(panel).findByText(/Sent packets \(raw JSON\)/)).toBeVisible();
    await waitFor(() => expect(packetBlocks(panel)).toHaveLength(2));
    const blocks = packetBlocks(panel).map((pre) => pre.textContent ?? "");
    expect(blocks.some((b) => b.includes(MORE))).toBe(true);
    expect(blocks.every((b) => b.includes('"J9271"'))).toBe(true);
  });

  it("test_ac5_no_raw_packet_block_without_packets", async () => {
    const panel = await openOrderChart([]);
    await waitFor(() => expect(within(panel).getByRole("region", { name: /simulated ehr order/i })).toBeVisible());
    expect(within(panel).queryByText(/Sent packets \(raw JSON\)/)).toBeNull();
    expect(packetBlocks(panel)).toHaveLength(0);
  });
});
