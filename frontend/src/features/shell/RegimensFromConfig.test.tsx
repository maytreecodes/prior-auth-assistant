// Task 31 AC4: the custom order's regimen select is filled from GET /simulation/regimens (config),
// not a hard-coded list. Recorded regimens: src/test/fixtures/regimens.json (today's four).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { reply, type Routes } from "@/test/api-mock";
import regimens from "@/test/fixtures/regimens.json";
import scenarios from "@/test/fixtures/scenarios.json";
import { renderApp } from "@/test/render";
import { visibleText } from "@/test/visible-text";

const INSURER = "Insurer";
const PATIENT = "Patient (synthetic)";
const REGIMEN = "Regimen";

// A served list that differs from today's four, so a hard-coded list can't pass these tests.
const SERVED = [
  { name: "Keytruda Qlex alone", codes: ["J9277"], products: [{ hcpcs: "J9277", name: "Keytruda Qlex" }] },
  {
    name: "Carboplatin + Keytruda",
    codes: ["J9045", "J9271"],
    products: [
      { hcpcs: "J9045", name: "carboplatin" },
      { hcpcs: "J9271", name: "Keytruda" },
    ],
  },
];

const ORDER_SENT = reply(202, { case_id: "case-0a1b2c3d4e5f", duplicate: false, event: { event_id: "sim-1" } });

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

async function waitForInsurers(dialog: HTMLElement) {
  await within(dialog).findByText(scenarios[0]!.title);
  await waitFor(() => expect(combo(dialog, INSURER)).toBeEnabled());
}

async function waitForRegimens(dialog: HTMLElement) {
  await waitFor(() => expect(combo(dialog, REGIMEN)).toBeEnabled());
}

async function optionNames(dialog: HTMLElement, name: string): Promise<string[]> {
  await userEvent.click(combo(dialog, name));
  const options = await screen.findAllByRole("option");
  const names = options.map((o) => (o.textContent ?? "").trim());
  await userEvent.keyboard("{Escape}");
  return names;
}

async function choose(dialog: HTMLElement, select: string, option: string | RegExp) {
  await userEvent.click(combo(dialog, select));
  await userEvent.click(await screen.findByRole("option", { name: option }));
}

async function sendAndReadBody(dialog: HTMLElement, calls: { method: string; path: string; body: unknown }[]) {
  const before = calls.filter((c) => c.path === "/simulation/ehr-order").length;
  await userEvent.click(sendButton(dialog));
  await waitFor(() => expect(calls.filter((c) => c.path === "/simulation/ehr-order")).toHaveLength(before + 1));
  return calls.filter((c) => c.path === "/simulation/ehr-order").at(-1)!.body as { patient_id: string; hcpcs: string[] };
}

/** A route that holds the request in flight until the test calls `release`. */
function heldRoute(body: unknown) {
  let release: () => void = () => {};
  const pending = new Promise<unknown>((resolve) => {
    release = () => resolve(body);
  });
  return { handler: () => pending, release: () => release() };
}

describe("AC4: the regimen select uses GET /simulation/regimens", () => {
  it("test_ac4_dialog_fetches_the_regimens_endpoint", async () => {
    const { dialog, calls } = await openDialog();
    await waitForRegimens(dialog);
    expect(calls.some((c) => c.method === "GET" && c.path === "/simulation/regimens")).toBe(true);
  });

  it("test_ac4_recorded_regimens_are_listed_in_served_order", async () => {
    const { dialog } = await openDialog();
    await waitForRegimens(dialog);
    expect(await optionNames(dialog, REGIMEN)).toEqual(regimens.map((r) => r.name));
  });

  it("test_ac4_served_regimens_replace_the_hard_coded_list", async () => {
    const { dialog } = await openDialog({ "GET /simulation/regimens": SERVED });
    await waitForRegimens(dialog);
    const names = await optionNames(dialog, REGIMEN);
    expect(names).toEqual(["Keytruda Qlex alone", "Carboplatin + Keytruda"]);
    expect(names).not.toContain("FOLFOX + Mvasi");
    expect(names).not.toContain("Keytruda alone");
  });

  it("test_ac4_send_posts_the_served_regimen_codes", async () => {
    const { dialog, calls } = await openDialog({ "GET /simulation/regimens": SERVED });
    await waitForInsurers(dialog);
    await waitForRegimens(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    await choose(dialog, REGIMEN, "Carboplatin + Keytruda");
    const body = await sendAndReadBody(dialog, calls);
    const demo1 = scenarios.find((s) => s.id === "demo-1")!;
    expect(body).toEqual({ patient_id: demo1.patient_id, hcpcs: ["J9045", "J9271"] });
  });

  it("test_ac4_regimen_select_is_disabled_while_loading", async () => {
    const held = heldRoute(SERVED);
    const { dialog } = await openDialog({ "GET /simulation/regimens": held.handler });
    await waitForInsurers(dialog);
    expect(combo(dialog, REGIMEN)).toBeDisabled();
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    expect(sendButton(dialog)).toBeDisabled();

    held.release();
    await waitForRegimens(dialog);
    expect(await optionNames(dialog, REGIMEN)).toEqual(["Keytruda Qlex alone", "Carboplatin + Keytruda"]);
  });

  it("test_ac4_endpoint_error_shows_an_error", async () => {
    const { dialog } = await openDialog({ "GET /simulation/regimens": reply(500, { detail: "regimens down" }) });
    expect(await within(dialog).findByText(/couldn't load the regimens/i)).toBeVisible();
  });
});

describe("edge cases", () => {
  it("test_edge_endpoint_fails_send_stays_disabled", async () => {
    const { dialog, calls } = await openDialog({ "GET /simulation/regimens": reply(500, { detail: "regimens down" }) });
    await within(dialog).findByText(/couldn't load the regimens/i);
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    expect(combo(dialog, REGIMEN)).toBeDisabled();
    expect(sendButton(dialog)).toBeDisabled();
    await userEvent.click(randomiseButton(dialog));
    expect(sendButton(dialog)).toBeDisabled();
    expect(calls.some((c) => c.path === "/simulation/ehr-order")).toBe(false);
  });

  it("test_edge_no_regimens_says_none_are_set_up", async () => {
    const { dialog } = await openDialog({ "GET /simulation/regimens": [] });
    expect(await within(dialog).findByText(/no regimens are set up/i)).toBeVisible();
  });

  it("test_edge_no_regimens_keeps_send_disabled_even_after_randomise", async () => {
    const { dialog, calls } = await openDialog({ "GET /simulation/regimens": [] });
    await within(dialog).findByText(/no regimens are set up/i);
    await waitForInsurers(dialog);
    await choose(dialog, INSURER, "Aetna");
    await choose(dialog, PATIENT, /^Demo case 1/);
    const regimen = combo(dialog, REGIMEN);
    if (!regimen.hasAttribute("disabled")) {
      await userEvent.click(regimen);
      expect(screen.queryAllByRole("option")).toHaveLength(0);
      await userEvent.keyboard("{Escape}");
    }
    expect(sendButton(dialog)).toBeDisabled();
    await userEvent.click(randomiseButton(dialog));
    expect(sendButton(dialog)).toBeDisabled();
    expect(calls.some((c) => c.path === "/simulation/ehr-order")).toBe(false);
  });

  it("test_edge_randomise_picks_from_the_served_regimens", async () => {
    const { dialog, calls } = await openDialog({ "GET /simulation/regimens": SERVED });
    await waitForInsurers(dialog);
    await waitForRegimens(dialog);
    const picked: string[][] = [];
    for (const value of [0, 0.5, 0.999]) {
      vi.spyOn(Math, "random").mockReturnValue(value);
      await userEvent.click(randomiseButton(dialog));
      vi.restoreAllMocks();
      expect(sendButton(dialog), `random=${value}`).toBeEnabled();
      const body = await sendAndReadBody(dialog, calls);
      expect(SERVED.map((r) => r.codes), `random=${value}`).toContainEqual(body.hcpcs);
      picked.push(body.hcpcs);
    }
    // The lowest and highest random values reach the first and the last served regimen.
    expect(picked[0]).toEqual(SERVED[0]!.codes);
    expect(picked[2]).toEqual(SERVED[1]!.codes);
  });

  it("test_edge_randomise_shows_the_served_regimen_name", async () => {
    const { dialog } = await openDialog({ "GET /simulation/regimens": SERVED });
    await waitForInsurers(dialog);
    await waitForRegimens(dialog);
    vi.spyOn(Math, "random").mockReturnValue(0);
    await userEvent.click(randomiseButton(dialog));
    vi.restoreAllMocks();
    expect(visibleText(combo(dialog, REGIMEN))).toContain("Keytruda Qlex alone");
  });
});
