import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy, reply } from "@/test/api-mock";
import coverage from "@/test/fixtures/coverage.json";
import health from "@/test/fixtures/health.json";
import ready from "@/test/fixtures/case-ready.json";
import queue from "@/test/fixtures/queue.json";
import scenarios from "@/test/fixtures/scenarios.json";
import { renderApp } from "@/test/render";

const BANNER = "UNREVIEWED CRITERIA — DEMO ONLY";
const g6 = scenarios.find((s) => s.id === "g6-keytruda-to-qlex")!;
const approved = {
  ...copy(ready),
  id: "case-seed-g6-keytruda-to-qlex",
  patient_id: g6.patient_id,
  status: "APPROVED",
};
const submitted = { ...copy(ready), status: "SUBMITTED" };
const empty = { transitions: [], steps: [], human_actions: [] };

function routesFor(c: { id: string }) {
  return {
    [`GET /cases/${c.id}`]: { ...c, plan_note: "note" },
    [`GET /cases/${c.id}/outbox`]: [],
    [`GET /cases/${c.id}/audit`]: empty,
    [`GET /logs?case_id=${c.id}`]: [],
  };
}

describe("demo-switch banner", () => {
  it("shows the red banner on every screen when the API reports the switch on", async () => {
    const on = { ...health, demo_allow_unreviewed_criteria: true };
    renderApp("#/", { "GET /health": on, "GET /cases": queue });
    expect(await screen.findByText(BANNER)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: /coverage/i }));
    expect(screen.getByText(BANNER)).toBeInTheDocument();
  });

  it("never shows it when the switch is off", async () => {
    renderApp("#/", { "GET /cases": queue });
    await screen.findByRole("row", { name: new RegExp(queue[0]!.id) });
    expect(screen.queryByText(BANNER)).not.toBeInTheDocument();
  });

  it("never shows it when health can't be read", async () => {
    renderApp("#/", { "GET /health": reply(500, { detail: "down" }), "GET /cases": queue });
    await screen.findByRole("row", { name: new RegExp(queue[0]!.id) });
    expect(screen.queryByText(BANNER)).not.toBeInTheDocument();
  });
});

describe("simulation controls", () => {
  /** Each named control must exist and carry the "Simulation" label: none may be filtered out. */
  const expectLabelled = (scope: HTMLElement, names: RegExp[]) => {
    for (const name of names) {
      const buttons = within(scope).getAllByRole("button", { name });
      for (const b of buttons) expect(b, String(name)).toHaveTextContent("Simulation");
    }
  };

  it("labels the EHR-order dialog and every control in it 'Simulation'", async () => {
    renderApp("#/", {
      "GET /cases": [],
      "POST /simulation/ehr-order": { case_id: "case-new", duplicate: false, event: { event_id: "sim-1" } },
      "POST /events/ehr-order": { case_id: "case-new", duplicate: true },
    });
    const open = await screen.findByRole("button", { name: /simulate ehr order/i });
    expect(open).toHaveTextContent("Simulation");
    await userEvent.click(open);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { level: 2 })).toHaveTextContent(/simulation/i);
    expect(within(dialog).getByText(scenarios[0]!.title)).toBeInTheDocument();
    const demoCount = scenarios.filter((s) => s.id.startsWith("demo-")).length;
    expect(within(dialog).getAllByRole("button", { name: /send order/i })).toHaveLength(demoCount);
    expectLabelled(dialog, [/send order/i, /send custom order/i, /randomise/i]);
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    await within(dialog).findByRole("button", { name: /resend last event/i });
    expectLabelled(dialog, [/resend last event/i]);
  });

  it("resending the last event shows that no duplicate case was created", async () => {
    const { calls } = renderApp("#/", {
      "GET /cases": [],
      "POST /simulation/ehr-order": { case_id: "case-new", duplicate: false, event: { event_id: "sim-1" } },
      "POST /events/ehr-order": reply(200, { case_id: "case-new", duplicate: true }),
    });
    await userEvent.click(await screen.findByRole("button", { name: /simulate ehr order/i }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    await userEvent.click(await within(dialog).findByRole("button", { name: /resend last event/i }));
    expect(await within(dialog).findByText(/same case.*no duplicate/i)).toBeInTheDocument();
    const resend = calls.find((c) => c.path === "/events/ehr-order");
    expect(resend?.body).toEqual({ event_id: "sim-1" });
  });

  it("labels the regimen-change control 'Simulation'", async () => {
    renderApp(`#/cases/${approved.id}`, routesFor(approved));
    await screen.findByRole("button", { name: /simulate regimen change/i });
    expectLabelled(document.body, [/simulate regimen change/i]);
  });

  it("labels each simulated insurer decision 'Simulation'", async () => {
    renderApp(`#/cases/${submitted.id}`, routesFor(submitted));
    await screen.findByRole("button", { name: /insurer approves/i });
    expectLabelled(document.body, [/insurer approves/i, /insurer denies/i, /insurer pends/i]);
  });

  it("offers no regimen change for a patient without a prepared one", async () => {
    const demo1 = scenarios.find((s) => s.id === "demo-1")!;
    const other = { ...approved, id: "case-other", patient_id: demo1.patient_id };
    renderApp(`#/cases/${other.id}`, routesFor(other));
    expect(await screen.findByRole("button", { name: /simulate regimen change/i })).toBeDisabled();
    expect(await screen.findByText(/no prepared regimen change/i)).toBeInTheDocument();
  });

  it("sends a regimen change for the approved case's own preset", async () => {
    const { calls } = renderApp(`#/cases/${approved.id}`, {
      ...routesFor(approved),
      "POST /simulation/regimen-change": reply(202, { case_id: "case-next", duplicate: false, event: {} }),
    });
    await userEvent.click(await screen.findByRole("button", { name: /simulate regimen change/i }));
    await waitFor(() => expect(calls.some((c) => c.path === "/simulation/regimen-change")).toBe(true));
    const post = calls.find((c) => c.path === "/simulation/regimen-change");
    expect(post?.body).toEqual({ case_id: approved.id, preset: "g6-keytruda-to-qlex" });
    // Task 24 AC4: the link reads in words; the case ID is only in its address.
    expect(await screen.findByRole("link", { name: "Open the new case" })).toHaveAttribute("href", "#/cases/case-next");
  });
});

describe("acting as", () => {
  it("sends the chosen user on every write", async () => {
    const { calls } = renderApp("#/", {
      "GET /cases": [],
      "POST /simulation/ehr-order": { case_id: "c", duplicate: false, event: { event_id: "e" } },
    });
    const picker = await screen.findByRole("combobox", { name: /acting as/i });
    await userEvent.click(picker);
    await userEvent.click(await screen.findByRole("option", { name: /Sam Rivera/ }));
    await userEvent.click(screen.getByRole("button", { name: /simulate ehr order/i }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.headers["x-acting-user"]).toBe("sam-coordinator");
  });
});

describe("coverage page", () => {
  it("shows payer × plan × drug with the document version, retrieved date and review state", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": coverage });
    const row = await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(within(row).getByText("Aetna")).toBeInTheDocument();
    expect(within(row).getByText(/Last review 10\/27\/2026/)).toBeInTheDocument();
    expect(within(row).getByText("2026-11-29")).toBeInTheDocument();
    expect(within(row).getByText(/not reviewed/i)).toBeInTheDocument();
  });

  it("shows an error message when the registry can't be read", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": reply(500, { detail: "boom" }) });
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load coverage/i);
  });
});

describe("acting as, remembered user", () => {
  it("falls back to the first known user when the remembered one no longer exists", async () => {
    window.localStorage.setItem("prior-auth.acting-user", "someone-removed");
    const { calls } = renderApp("#/", {
      "GET /cases": [],
      "POST /simulation/ehr-order": { case_id: "c", duplicate: false, event: { event_id: "e" } },
    });
    const picker = await screen.findByRole("combobox", { name: /acting as/i });
    await waitFor(() => expect(picker).toHaveTextContent("Maitri")); // once /users has loaded
    await userEvent.click(screen.getByRole("button", { name: /simulate ehr order/i }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getAllByRole("button", { name: /send order/i })[0]!);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.headers["x-acting-user"]).toBe("maitri");
  });
});


describe("scenario cards (AC11)", () => {
  /** The smallest element around a scenario's title that holds exactly one "Send order" button. */
  const cardOf = (title: HTMLElement) => {
    let el: HTMLElement | null = title;
    while (el && within(el).queryAllByRole("button", { name: /send order/i }).length !== 1) {
      el = el.parentElement;
    }
    return el!;
  };

  it("shows each demo scenario's cancer and expected path on its card", async () => {
    renderApp("#/", { "GET /cases": [] });
    await userEvent.click(await screen.findByRole("button", { name: /simulate ehr order/i }));
    const dialog = await screen.findByRole("dialog");
    const demos = scenarios.filter((s) => s.id.startsWith("demo-"));
    expect(demos).toHaveLength(5);
    for (const s of demos) {
      expect(s.cancer, s.id).toBeTruthy();
      expect(s.expected_path, s.id).toBeTruthy();
      const card = cardOf(within(dialog).getByText(s.title));
      expect(within(card).getByText(s.cancer!, { exact: false })).toBeInTheDocument();
      expect(within(card).getByText(s.expected_path!, { exact: false })).toBeInTheDocument();
    }
  });
});
