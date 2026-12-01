// Task 24 on the Coverage page and the Simulate EHR order dialog: plan names (AC5), plain links to
// a case (AC4), no developer instructions (AC10), and scenarios named in words (AC13).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy, reply } from "@/test/api-mock";
import coverage from "@/test/fixtures/coverage.json";
import scenarios from "@/test/fixtures/scenarios.json";
import { renderApp } from "@/test/render";
import { visibleText } from "@/test/visible-text";

const NEW_CASE = "case-0a1b2c3d4e5f";

async function openDialog(routes = {}) {
  const api = renderApp("#/", { "GET /cases": [], ...routes });
  await userEvent.click(await screen.findByRole("button", { name: /simulate ehr order/i }));
  return { ...api, dialog: await screen.findByRole("dialog") };
}

/** The smallest element around a scenario's title that holds exactly one "Send order" button. */
function cardOf(title: HTMLElement): HTMLElement {
  let el: HTMLElement | null = title;
  while (el && within(el).queryAllByRole("button", { name: /send order/i }).length !== 1) el = el.parentElement;
  return el!;
}

describe("AC5: the Coverage page shows the plan by its registry name", () => {
  it("test_ac5_coverage_plan_shows_its_name", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": coverage });
    const row = await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(within(row).getByText("Aetna Commercial")).toBeVisible();
    expect(visibleText(row)).not.toContain("aetna-commercial");
  });

  it("test_edge_coverage_unknown_plan_shows_its_id", async () => {
    const rows = copy(coverage).map((r) => ({ ...r, plan_name: null }));
    renderApp("#/coverage", { "GET /registry/coverage": rows });
    const row = await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(within(row).getByText("aetna-commercial")).toBeVisible();
  });
});

describe("AC10: the Coverage empty state gives no script path or command", () => {
  it("test_ac10_coverage_empty_state_has_no_script_path", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": [] });
    expect(await screen.findByText(/no coverage yet/i)).toBeVisible();
    const text = visibleText();
    expect(text).not.toMatch(/scripts\/|\.py\b|sync_registry|uv run|python/);
  });
});

describe("AC5: the Simulate EHR order dialog shows the plan by its name", () => {
  it("test_ac5_scenario_card_shows_the_plan_name", async () => {
    const { dialog } = await openDialog();
    const demo1 = scenarios.find((s) => s.id === "demo-1")!;
    const card = cardOf(within(dialog).getByText(demo1.title));
    expect(visibleText(card)).toContain("Aetna Commercial");
    expect(visibleText(card)).not.toContain("aetna-commercial");
  });

  it("test_edge_scenario_with_an_unknown_plan_shows_its_id", async () => {
    const items = copy(scenarios).map((s) => (s.id === "demo-1" ? { ...s, plan_name: null } : s));
    const { dialog } = await openDialog({ "GET /simulation/scenarios": items });
    const card = cardOf(within(dialog).getByText(scenarios[0]!.title));
    expect(visibleText(card)).toContain("aetna-commercial");
  });
});

describe("AC4: the dialog links to the case in words, not by its ID", () => {
  it("test_ac4_after_sending_an_order_the_link_reads_open_the_case", async () => {
    const { dialog } = await openDialog({
      "POST /simulation/ehr-order": reply(202, { case_id: NEW_CASE, duplicate: false, event: { event_id: "sim-1" } }),
    });
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    const link = await within(dialog).findByRole("link", { name: "Open the case" });
    expect(link).toHaveAttribute("href", `#/cases/${NEW_CASE}`);
    expect(visibleText(dialog)).not.toContain(NEW_CASE);
  });

  it("test_ac4_a_duplicate_order_also_links_with_open_the_case", async () => {
    const { dialog } = await openDialog({
      "POST /simulation/ehr-order": reply(200, { case_id: NEW_CASE, duplicate: true, event: { event_id: "sim-1" } }),
    });
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    const link = await within(dialog).findByRole("link", { name: "Open the case" });
    expect(link).toHaveAttribute("href", `#/cases/${NEW_CASE}`);
  });
});

describe("AC10: the dialog doesn't name golden cases or the build version", () => {
  it("test_ac10_resend_hint_has_no_golden_case_name", async () => {
    const { dialog } = await openDialog({
      "POST /simulation/ehr-order": reply(202, { case_id: NEW_CASE, duplicate: false, event: { event_id: "sim-1" } }),
    });
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    await within(dialog).findByRole("button", { name: /resend last event/i });
    const text = visibleText(dialog);
    expect(text).not.toMatch(/\bG13\b|golden case/i);
    expect(text).not.toMatch(/\bv1\b/);
  });
});

describe("AC13: the dialog names scenarios in words, never by ID", () => {
  const ids = scenarios.map((s) => s.id);
  const demos = scenarios.filter((s) => s.id.startsWith("demo-"));

  async function openPatientList(dialog: HTMLElement) {
    await userEvent.click(within(dialog).getByRole("combobox", { name: "Patient (synthetic)" }));
    return screen.findAllByRole("option");
  }

  /** Task 30: the patient list opens only once an insurer is chosen. */
  async function chooseInsurer(dialog: HTMLElement, name: string) {
    await userEvent.click(await within(dialog).findByRole("combobox", { name: "Insurer" }));
    await userEvent.click(await screen.findByRole("option", { name }));
  }

  async function insurerNames(dialog: HTMLElement) {
    const insurer = within(dialog).getByRole("combobox", { name: "Insurer" });
    await waitFor(() => expect(insurer).toBeEnabled());
    await userEvent.click(insurer);
    const names = (await screen.findAllByRole("option")).map((o) => o.textContent ?? "");
    await userEvent.keyboard("{Escape}");
    return names;
  }

  it("test_ac13_each_demo_card_shows_demo_case_n", async () => {
    const { dialog } = await openDialog();
    expect(demos.length).toBe(5);
    for (const s of demos) {
      const card = cardOf(within(dialog).getByText(s.title));
      const n = s.id.replace("demo-", "");
      expect(visibleText(card)).toContain(`Demo case ${n}`);
      expect(visibleText(card)).not.toContain(s.id);
    }
  });

  it("test_ac13_patient_list_names_each_scenario_in_words", async () => {
    const { dialog } = await openDialog();
    const names: string[] = [];
    for (const insurer of await insurerNames(dialog)) {
      await chooseInsurer(dialog, insurer);
      names.push(...(await openPatientList(dialog)).map((o) => o.textContent ?? ""));
      await userEvent.keyboard("{Escape}");
    }
    expect(names).toHaveLength(scenarios.length);
    expect(names.some((n) => n.includes("Demo case 1"))).toBe(true);
    expect(names.some((n) => n.includes("Test case G14"))).toBe(true);
    expect(names.some((n) => n.includes("Spare patient 1"))).toBe(true);
    for (const name of names) for (const id of ids) expect(name).not.toContain(id);
  });

  it("test_ac13_choosing_a_patient_shows_its_name_not_its_id", async () => {
    const { dialog } = await openDialog();
    await chooseInsurer(dialog, "UnitedHealthcare");
    await openPatientList(dialog);
    await userEvent.click(screen.getByRole("option", { name: /Test case G14/ }));
    const trigger = within(dialog).getByRole("combobox", { name: "Patient (synthetic)" });
    expect(visibleText(trigger)).toContain("Test case G14");
    expect(visibleText(trigger)).not.toContain("g14-uhc-mvasi");
  });

  it("test_edge_ac13_no_scenario_id_is_visible_in_the_open_dialog", async () => {
    const { dialog } = await openDialog();
    await within(dialog).findByText(demos[0]!.title);
    const closed = visibleText(dialog);
    for (const id of ids) expect(closed).not.toContain(id);
    for (const insurer of await insurerNames(dialog)) {
      await chooseInsurer(dialog, insurer);
      await openPatientList(dialog);
      const withList = visibleText(document.body);
      for (const id of ids) expect(withList, `${id} visible with the ${insurer} patient list open`).not.toContain(id);
      await userEvent.keyboard("{Escape}");
    }
  });
});
