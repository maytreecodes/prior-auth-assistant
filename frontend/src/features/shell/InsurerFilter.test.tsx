// Task 30: the custom order in Simulate EHR order asks for the insurer first, then lists only that
// insurer's prepared patients. Recorded scenarios: src/test/fixtures/scenarios.json.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { copy, reply, type Routes } from "@/test/api-mock";
import scenarios from "@/test/fixtures/scenarios.json";
import { renderApp } from "@/test/render";
import { developerReferences, visibleText } from "@/test/visible-text";
import { payerName, scenarioName } from "@/lib/format";

const INSURER = "Insurer";
const PATIENT = "Patient (synthetic)";
const REGIMEN = "Regimen";
const HELP_TEXT =
  "Choose an insurer, then one of its prepared patients (insurance comes from each patient's synthetic coverage) and a " +
  "supported regimen. A random mix often lacks the evidence its policy needs, so it usually lands in Needs documents or " +
  "Needs human review.";
const OLD_HELP_TEXT = "Any prepared patient with a supported regimen";

// The four supported regimens, by their HCPCS codes (Task 31 moves them to config, unchanged).
const REGIMEN_CODES = [
  ["J9045", "J9305", "J9271"],
  ["J9271"],
  ["J9263", "J0640", "J9190", "Q5107"],
  ["J9206", "J0640", "J9190", "Q5107"],
];

const ORDER_SENT = reply(202, { case_id: "case-0a1b2c3d4e5f", duplicate: false, event: { event_id: "sim-1" } });
const byPayer = (payer: string) => scenarios.filter((s) => s.payer === payer);
const supported = scenarios.filter((s) => ["aetna", "uhc", "cms"].includes(s.payer));

afterEach(() => {
  vi.restoreAllMocks();
});

async function openDialog(routes: Routes = {}) {
  const api = renderApp("#/", { "GET /cases": [], "POST /simulation/ehr-order": ORDER_SENT, ...routes });
  await userEvent.click(await screen.findByRole("button", { name: /simulate ehr order/i }));
  const dialog = await screen.findByRole("dialog");
  return { ...api, dialog };
}

const combo = (dialog: HTMLElement, name: string) => within(dialog).getByRole("combobox", { name });
const sendButton = (dialog: HTMLElement) => within(dialog).getByRole("button", { name: /send custom order/i });
const randomiseButton = (dialog: HTMLElement) => within(dialog).getByRole("button", { name: /randomise/i });

/** Open a select and return the visible text of each of its options. */
async function optionNames(dialog: HTMLElement, name: string): Promise<string[]> {
  await userEvent.click(combo(dialog, name));
  const options = await screen.findAllByRole("option");
  return options.map((o) => (o.textContent ?? "").trim());
}

/** Wait until the scenarios have loaded (the insurer list has the recorded insurers). */
async function waitForInsurers(dialog: HTMLElement, title = scenarios[0]!.title) {
  await within(dialog).findByText(title);
  await waitFor(() => expect(combo(dialog, INSURER)).toBeEnabled());
}

async function choose(dialog: HTMLElement, select: string, option: string | RegExp) {
  await userEvent.click(combo(dialog, select));
  await userEvent.click(await screen.findByRole("option", { name: option }));
}

/** The one recorded scenario whose name is shown in the patient select. */
function shownPatient(dialog: HTMLElement) {
  const text = visibleText(combo(dialog, PATIENT));
  const matches = scenarios.filter((s) => new RegExp(`${scenarioName(s.id)}(?!\\d)`).test(text));
  return matches.length === 1 ? matches[0]! : null;
}

async function sendAndReadBody(dialog: HTMLElement, calls: { method: string; path: string; body: unknown }[]) {
  const before = calls.filter((c) => c.path === "/simulation/ehr-order").length;
  await userEvent.click(sendButton(dialog));
  await waitFor(() => expect(calls.filter((c) => c.path === "/simulation/ehr-order")).toHaveLength(before + 1));
  return calls.filter((c) => c.path === "/simulation/ehr-order").at(-1)!.body as { patient_id: string; hcpcs: string[] };
}

describe("AC1: the custom order asks for the insurer first", () => {
  it("test_ac1_insurer_select_lists_each_insurer_by_name_sorted", async () => {
    const { dialog } = await openDialog({ "GET /simulation/scenarios": supported });
    await waitForInsurers(dialog);
    expect(await optionNames(dialog, INSURER)).toEqual(["Aetna", "Medicare (CMS)", "UnitedHealthcare"]);
  });

  it("test_ac1_insurer_select_comes_before_the_patient_select", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    const insurer = combo(dialog, INSURER);
    const patient = combo(dialog, PATIENT);
    expect(insurer.compareDocumentPosition(patient) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("test_ac1_recorded_scenarios_list_each_insurer_once_in_name_order", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    const names = await optionNames(dialog, INSURER);
    expect(new Set(names).size).toBe(names.length);
    expect(names).toEqual(["Aetna", "Cigna", "Medicare (CMS)", "UnitedHealthcare"]);
  });

  it("test_ac1_an_insurer_no_patient_has_is_not_listed", async () => {
    const onlyUhc = byPayer("uhc");
    const { dialog } = await openDialog({ "GET /simulation/scenarios": onlyUhc });
    await waitForInsurers(dialog, onlyUhc[0]!.title);
    expect(await optionNames(dialog, INSURER)).toEqual(["UnitedHealthcare"]);
  });
});

describe("AC2: the patient list is filtered to the chosen insurer", () => {
  it("test_ac2_patient_select_is_disabled_until_an_insurer_is_chosen", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    expect(combo(dialog, PATIENT)).toBeDisabled();
    await choose(dialog, INSURER, "Aetna");
    expect(combo(dialog, PATIENT)).toBeEnabled();
  });

  it("test_ac2_choosing_aetna_lists_only_aetna_patients", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    const names = await optionNames(dialog, PATIENT);
    const aetna = byPayer("aetna");
    expect(names).toHaveLength(aetna.length);
    for (const s of aetna) expect(names.some((n) => n.startsWith(scenarioName(s.id))), s.id).toBe(true);
    for (const s of scenarios.filter((x) => x.payer !== "aetna")) {
      const other = new RegExp(`^${scenarioName(s.id)}(?!\\d)`);
      expect(names.some((n) => other.test(n)), `${s.id} listed under Aetna`).toBe(false);
    }
  });

  it("test_ac2_choosing_unitedhealthcare_lists_only_its_patients", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "UnitedHealthcare");
    const names = await optionNames(dialog, PATIENT);
    expect(names).toHaveLength(byPayer("uhc").length);
    expect(names.some((n) => n.startsWith("Demo case 3"))).toBe(true);
    expect(names.some((n) => n.startsWith("Demo case 5"))).toBe(true);
    expect(names.some((n) => n.startsWith("Test case G14"))).toBe(true);
    expect(names.some((n) => n.startsWith("Demo case 1"))).toBe(false);
  });
});

describe("AC3: changing the insurer clears a patient who doesn't have it", () => {
  it("test_ac3_switching_insurer_clears_the_chosen_patient", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    await choose(dialog, REGIMEN, "Keytruda alone");
    expect(visibleText(combo(dialog, PATIENT))).toContain("Demo case 1");
    expect(sendButton(dialog)).toBeEnabled();

    await choose(dialog, INSURER, "UnitedHealthcare");
    expect(visibleText(combo(dialog, PATIENT))).not.toContain("Demo case 1");
    expect(sendButton(dialog)).toBeDisabled();
  });

  it("test_ac3_after_switching_the_list_holds_the_new_insurers_patients", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    await choose(dialog, INSURER, "Medicare (CMS)");
    expect(await optionNames(dialog, PATIENT)).toHaveLength(1);
  });
});

describe("AC4: Randomise picks an insurer, then one of its patients, then a regimen", () => {
  it("test_ac4_randomise_with_no_insurer_picks_a_consistent_insurer_patient_and_regimen", async () => {
    const { dialog, calls } = await openDialog();
    await waitForInsurers(dialog);
    for (const value of [0, 0.34, 0.67, 0.999]) {
      vi.spyOn(Math, "random").mockReturnValue(value);
      await userEvent.click(randomiseButton(dialog));
      vi.restoreAllMocks();
      const insurer = visibleText(combo(dialog, INSURER));
      const patient = shownPatient(dialog);
      expect(patient, `random=${value}: a patient is chosen`).not.toBeNull();
      expect(payerName(patient!.payer), `random=${value}: the patient has the chosen insurer`).toBe(insurer);
      expect(sendButton(dialog)).toBeEnabled();
      const body = await sendAndReadBody(dialog, calls);
      expect(body.patient_id).toBe(patient!.patient_id);
      expect(REGIMEN_CODES).toContainEqual(body.hcpcs);
    }
  });

  it("test_ac4_randomise_keeps_an_insurer_already_chosen", async () => {
    const { dialog, calls } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "UnitedHealthcare");
    const uhcIds = byPayer("uhc").map((s) => s.patient_id);
    for (const value of [0, 0.5, 0.999]) {
      vi.spyOn(Math, "random").mockReturnValue(value);
      await userEvent.click(randomiseButton(dialog));
      vi.restoreAllMocks();
      expect(visibleText(combo(dialog, INSURER)), `random=${value}`).toBe("UnitedHealthcare");
      const body = await sendAndReadBody(dialog, calls);
      expect(uhcIds, `random=${value}: patient has UnitedHealthcare`).toContain(body.patient_id);
      expect(REGIMEN_CODES).toContainEqual(body.hcpcs);
    }
  });

  it("test_ac4_randomise_with_a_one_patient_insurer_picks_that_patient", async () => {
    const { dialog, calls } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Medicare (CMS)");
    vi.spyOn(Math, "random").mockReturnValue(0.999);
    await userEvent.click(randomiseButton(dialog));
    vi.restoreAllMocks();
    const body = await sendAndReadBody(dialog, calls);
    expect(body.patient_id).toBe(byPayer("cms")[0]!.patient_id);
  });
});

describe("AC5: Send works as today", () => {
  it("test_ac5_send_posts_patient_id_and_codes_only", async () => {
    const { dialog, calls } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    await choose(dialog, REGIMEN, "Keytruda alone");
    const body = await sendAndReadBody(dialog, calls);
    const demo1 = scenarios.find((s) => s.id === "demo-1")!;
    expect(body).toEqual({ patient_id: demo1.patient_id, hcpcs: ["J9271"] });
  });

  it("test_ac5_send_for_a_multi_drug_regimen_posts_all_codes_in_order", async () => {
    const { dialog, calls } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "UnitedHealthcare");
    await choose(dialog, PATIENT, /^Test case G14/);
    await choose(dialog, REGIMEN, "FOLFOX + Mvasi");
    const body = await sendAndReadBody(dialog, calls);
    const g14 = scenarios.find((s) => s.id === "g14-uhc-mvasi")!;
    expect(body).toEqual({ patient_id: g14.patient_id, hcpcs: ["J9263", "J0640", "J9190", "Q5107"] });
  });
});

describe("AC6: the help text explains insurer first", () => {
  it("test_ac6_help_text_reads_choose_an_insurer_first", async () => {
    const { dialog } = await openDialog();
    expect(within(dialog).getByText(HELP_TEXT)).toBeVisible();
  });

  it("test_ac6_old_help_text_is_gone", async () => {
    const { dialog } = await openDialog();
    expect(visibleText(dialog)).not.toContain(OLD_HELP_TEXT);
  });
});

describe("edge cases", () => {
  it("test_edge_scenarios_fail_to_load_shows_error_and_disables_selects", async () => {
    const { dialog } = await openDialog({ "GET /simulation/scenarios": reply(500, { detail: "down" }) });
    expect(await within(dialog).findByText(/couldn't load the scenarios/i)).toBeVisible();
    expect(combo(dialog, INSURER)).toBeDisabled();
    expect(combo(dialog, PATIENT)).toBeDisabled();
    expect(sendButton(dialog)).toBeDisabled();
  });

  it("test_edge_insurer_with_one_patient_offers_only_that_patient", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Medicare (CMS)");
    const names = await optionNames(dialog, PATIENT);
    expect(names).toHaveLength(1);
    expect(names[0]).toMatch(/^Demo case 4(?!\d)/);
  });

  it("test_edge_no_scenarios_means_no_insurers_and_send_disabled", async () => {
    const { dialog, calls } = await openDialog({ "GET /simulation/scenarios": [] });
    await waitFor(() => expect(calls.some((c) => c.path === "/simulation/scenarios")).toBe(true));
    await within(dialog).findByRole("combobox", { name: INSURER });
    const insurer = combo(dialog, INSURER);
    if (!insurer.hasAttribute("disabled")) {
      await userEvent.click(insurer);
      expect(screen.queryAllByRole("option")).toHaveLength(0);
      await userEvent.keyboard("{Escape}");
    }
    expect(combo(dialog, PATIENT)).toBeDisabled();
    expect(sendButton(dialog)).toBeDisabled();
    await userEvent.click(randomiseButton(dialog));
    expect(sendButton(dialog)).toBeDisabled();
  });

  it("test_edge_send_stays_disabled_until_insurer_patient_and_regimen_are_chosen", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    expect(sendButton(dialog)).toBeDisabled();
    await choose(dialog, INSURER, "Aetna");
    expect(sendButton(dialog)).toBeDisabled();
    await choose(dialog, REGIMEN, "Keytruda alone");
    expect(sendButton(dialog)).toBeDisabled();
    await choose(dialog, PATIENT, /^Spare patient 1/);
    expect(sendButton(dialog)).toBeEnabled();
  });

  it("test_edge_regimen_without_insurer_keeps_send_disabled", async () => {
    const { dialog } = await openDialog();
    await waitForInsurers(dialog);
    await choose(dialog, REGIMEN, "Keytruda alone");
    expect(sendButton(dialog)).toBeDisabled();
  });

  it("test_edge_developer_text_sweep_finds_no_payer_ids_in_the_dialog", async () => {
    const payerIds = /\b(aetna|uhc|cms|cigna)\b/; // case-sensitive on purpose: "Aetna", "Cigna" and "Medicare (CMS)" pass
    const { dialog } = await openDialog({ "GET /simulation/scenarios": copy(scenarios) });
    await waitForInsurers(dialog);
    expect(visibleText(dialog)).not.toMatch(payerIds);

    await userEvent.click(combo(dialog, INSURER));
    await screen.findAllByRole("option");
    const withInsurers = visibleText(document.body);
    expect(withInsurers, "insurer list open").not.toMatch(payerIds);
    expect(developerReferences(withInsurers)).toEqual([]);
    await userEvent.click(screen.getByRole("option", { name: "Aetna" }));

    await userEvent.click(combo(dialog, PATIENT));
    await screen.findAllByRole("option");
    const withPatients = visibleText(document.body);
    expect(withPatients, "patient list open").not.toMatch(payerIds);
    expect(developerReferences(withPatients)).toEqual([]);
  });
});
