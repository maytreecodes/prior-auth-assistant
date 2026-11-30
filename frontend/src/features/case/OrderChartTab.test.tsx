// Task 22: the "Order & chart" tab. The simulated EHR order the agent received and the synthetic
// chart it read, readable first, with a "View raw FHIR" toggle for the exact JSON.
// Fixtures are hand-written here and fully synthetic (no real people, no real member ids).
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { copy, mockApi, reply, type Routes } from "@/test/api-mock";
import health from "@/test/fixtures/health.json";
import ready from "@/test/fixtures/case-ready.json";
import scenarios from "@/test/fixtures/scenarios.json";
import users from "@/test/fixtures/users.json";
import { renderApp } from "@/test/render";

const CASE_ID = ready.id;
const PATIENT_ID = ready.patient_id;

// GET /cases/{id}/order: the stored EHR order event, each drug with its registry product name.
const ORDER = {
  event_id: "evt-demo-1",
  kind: "order",
  patient_id: PATIENT_ID,
  ordered_on: "2026-11-28",
  drugs: [
    { hcpcs: "J9045", dose: "AUC 5 IV day 1 every 3 weeks", product_name: "carboplatin" },
    { hcpcs: "J9305", dose: "500 mg/m2 IV day 1 every 3 weeks", product_name: "pemetrexed" },
    { hcpcs: "J9271", dose: "200 mg IV day 1 every 3 weeks", product_name: "Keytruda" },
  ],
  replaces_case_id: null,
};

const NOTE_TEXT = "Synthetic consult note: plan carboplatin, pemetrexed and pembrolizumab.";
const RAW_ONLY = "Raw-only lab value 7731"; // an Observation: counted in the readable view, shown only raw

const patientResource = {
  resourceType: "Patient",
  id: PATIENT_ID,
  name: [{ family: "Testfamily000", given: ["Testgiven000"] }],
  gender: "male",
  birthDate: "1968-06-21",
};

// GET /cases/{id}/chart: the FHIR bundle exactly as the chart port returned it.
const CHART = {
  resourceType: "Bundle",
  type: "collection",
  entry: [
    { resource: patientResource },
    {
      resource: {
        resourceType: "Coverage",
        id: "cov-1",
        status: "active",
        subscriberId: "SYN-TEST-0001",
        payor: [{ display: "aetna" }],
        class: [{ type: { text: "plan" }, value: "aetna-commercial", name: "aetna-commercial" }],
      },
    },
    {
      resource: {
        resourceType: "Condition",
        id: "dx-1",
        code: { text: "Malignant neoplasm of upper lobe, right bronchus or lung" },
        stage: [{ summary: { text: "Stage IV (metastatic)" } }],
        onsetDateTime: "2026-09-22",
      },
    },
    {
      resource: {
        resourceType: "MedicationRequest",
        id: "mr-1",
        status: "active",
        medicationCodeableConcept: { coding: [{ code: "J9271", display: "pembrolizumab" }], text: "pembrolizumab" },
        dosageInstruction: [{ text: "200 mg IV day 1 every 3 weeks" }],
      },
    },
    {
      resource: {
        resourceType: "DocumentReference",
        id: "note-1",
        status: "current",
        type: { text: "oncology consult note" },
        date: "2026-11-26",
        content: [{ attachment: { contentType: "text/plain", data: btoa(NOTE_TEXT) } }],
      },
    },
    { resource: { resourceType: "Observation", id: "obs-1", status: "final", code: { text: RAW_ONLY } } },
    { resource: { resourceType: "Observation", id: "obs-2", status: "final", code: { text: "Raw-only lab value 2" } } },
    { resource: { resourceType: "Procedure", id: "proc-1", status: "completed", code: { text: "Raw-only biopsy" } } },
  ],
};

type Bundle = typeof CHART;

function chartWith(entries: Array<{ resource: Record<string, unknown> }>): Bundle {
  return { ...copy(CHART), entry: entries } as unknown as Bundle;
}

function routes(extra: Routes = {}): Routes {
  return {
    [`GET /cases/${CASE_ID}`]: ready,
    [`GET /cases/${CASE_ID}/outbox`]: [],
    [`GET /cases/${CASE_ID}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${CASE_ID}`]: [],
    [`GET /cases/${CASE_ID}/order`]: ORDER,
    [`GET /cases/${CASE_ID}/chart`]: CHART,
    ...extra,
  };
}

/** Open the case page and its "Order & chart" tab; returns the open tab panel. */
async function openTab(extra: Routes = {}): Promise<HTMLElement> {
  renderApp(`#/cases/${CASE_ID}`, routes(extra));
  await userEvent.click(await screen.findByRole("tab", { name: "Order & chart" }));
  return screen.getByRole("tabpanel");
}

async function orderRegion(panel: HTMLElement): Promise<HTMLElement> {
  return within(panel).findByRole("region", { name: /simulated ehr order/i });
}

async function chartSection(panel: HTMLElement, name: RegExp): Promise<HTMLElement> {
  return within(panel).findByRole("region", { name });
}

beforeEach(() => {
  // Only Date is faked: the patient's age is the same whether counted to today or the order date.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-30T12:00:00Z"));
});

afterEach(() => {
  vi.useRealTimers();
});

// ---- AC3: the tab

describe("AC3: an Order & chart tab next to Outbox, Audit trail and Logs", () => {
  it("adds the tab to the case page's tab list", async () => {
    renderApp(`#/cases/${CASE_ID}`, routes());
    const orderTab = await screen.findByRole("tab", { name: "Order & chart" });
    const tabs = within(orderTab.closest("[role=tablist]") as HTMLElement).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(
      expect.arrayContaining(["Outbox", "Audit trail", "Logs", "Order & chart"]),
    );
  });

  it("labels the order as simulated and the chart as synthetic, not real data", async () => {
    const panel = await openTab();
    expect(await within(panel).findByText("Simulated EHR order")).toBeVisible();
    expect(within(panel).getByText("Synthetic patient chart: not real data")).toBeVisible();
  });

  it("asks the order and chart endpoints for this case", async () => {
    const { calls } = renderApp(`#/cases/${CASE_ID}`, routes());
    await userEvent.click(await screen.findByRole("tab", { name: "Order & chart" }));
    await within(screen.getByRole("tabpanel")).findByText("Simulated EHR order");
    const paths = calls.map((c) => `${c.method} ${c.path}`);
    expect(paths).toContain(`GET /cases/${CASE_ID}/order`);
    expect(paths).toContain(`GET /cases/${CASE_ID}/chart`);
  });
});

// ---- AC4: readable order

describe("AC4: the readable order", () => {
  it("shows the order date and that it's a new order", async () => {
    const region = await orderRegion(await openTab());
    expect(await within(region).findByText(/2026-11-28/)).toBeVisible();
    expect(within(region).getByText(/new order/i)).toBeVisible();
    expect(within(region).queryByText(/regimen change/i)).not.toBeInTheDocument();
  });

  it("shows one line per drug with product name, billing code and dose", async () => {
    const region = await orderRegion(await openTab());
    await within(region).findByText(/Keytruda/);
    const lines = within(region).getAllByRole("listitem");
    expect(lines).toHaveLength(ORDER.drugs.length);
    ORDER.drugs.forEach((drug, i) => {
      expect(lines[i]).toHaveTextContent(drug.product_name);
      expect(lines[i]).toHaveTextContent(drug.hcpcs);
      expect(lines[i]).toHaveTextContent(drug.dose);
    });
  });

  it("edge: a regimen-change case shows its own event as a regimen change", async () => {
    const change = {
      ...copy(ORDER),
      event_id: "sim-rc-0123456789ab",
      kind: "regimen_change",
      ordered_on: "2026-11-30",
      drugs: [{ hcpcs: "J9277", dose: null, product_name: "Keytruda Qlex" }],
      replaces_case_id: "case-seed-g6-keytruda-to-qlex",
    };
    const region = await orderRegion(await openTab({ [`GET /cases/${CASE_ID}/order`]: change }));
    expect(await within(region).findByText(/regimen change/i)).toBeVisible();
    expect(within(region).queryByText(/new order/i)).not.toBeInTheDocument();
    expect(within(region).getByText(/2026-11-30/)).toBeVisible();
    const [line] = within(region).getAllByRole("listitem");
    expect(line).toHaveTextContent("Keytruda Qlex");
    expect(line).toHaveTextContent("J9277");
  });

  it("edge: a drug code missing from the registry shows the code without a name", async () => {
    const unknown = {
      ...copy(ORDER),
      drugs: [{ hcpcs: "J9999", dose: "100 mg IV once", product_name: null }],
    };
    const region = await orderRegion(await openTab({ [`GET /cases/${CASE_ID}/order`]: unknown }));
    await within(region).findByText(/J9999/);
    const [line] = within(region).getAllByRole("listitem");
    expect(line).toHaveTextContent("J9999");
    expect(line).toHaveTextContent("100 mg IV once");
    expect(line!.textContent).not.toMatch(/null|undefined/);
  });

  it("edge: a drug with no dose shows a dash and doesn't crash", async () => {
    const noDose = { ...copy(ORDER), drugs: [{ hcpcs: "J9271", dose: null, product_name: "Keytruda" }] };
    const region = await orderRegion(await openTab({ [`GET /cases/${CASE_ID}/order`]: noDose }));
    await within(region).findByText(/Keytruda/);
    const [line] = within(region).getAllByRole("listitem");
    expect(line).toHaveTextContent("—");
    expect(line!.textContent).not.toMatch(/null|undefined/);
  });
});

// ---- AC5: readable chart

describe("AC5: the readable chart", () => {
  it("Patient: age and sex", async () => {
    const section = await chartSection(await openTab(), /^patient$/i);
    expect(section).toHaveTextContent(/\b58\b/); // born 1968-06-21
    expect(section).toHaveTextContent(/\bmale\b/i);
  });

  it("Insurance: insurer, plan and member ID", async () => {
    const section = await chartSection(await openTab(), /^insurance$/i);
    expect(section).toHaveTextContent(/aetna/i);
    expect(section).toHaveTextContent("aetna-commercial");
    expect(section).toHaveTextContent("SYN-TEST-0001");
  });

  it("Diagnoses: name, stage and onset", async () => {
    const section = await chartSection(await openTab(), /^diagnoses$/i);
    expect(section).toHaveTextContent("Malignant neoplasm of upper lobe, right bronchus or lung");
    expect(section).toHaveTextContent("Stage IV (metastatic)");
    expect(section).toHaveTextContent("2026-09-22");
  });

  it("Medication orders: drug, code, dose and status", async () => {
    const section = await chartSection(await openTab(), /^medication orders$/i);
    expect(section).toHaveTextContent("pembrolizumab");
    expect(section).toHaveTextContent("J9271");
    expect(section).toHaveTextContent("200 mg IV day 1 every 3 weeks");
    expect(section).toHaveTextContent(/active/i);
  });

  it("Notes: the decoded note text, not the base64 data", async () => {
    const section = await chartSection(await openTab(), /^notes$/i);
    expect(section).toHaveTextContent(NOTE_TEXT);
    expect(section).not.toHaveTextContent(btoa(NOTE_TEXT));
  });

  it("counts other resource types under Other records instead of listing them", async () => {
    const panel = await openTab();
    const section = await chartSection(panel, /^other records$/i);
    expect(section).toHaveTextContent(/\b3\b/); // 2 Observations + 1 Procedure
    expect(within(panel).queryByText(RAW_ONLY)).not.toBeInTheDocument();
  });

  it("edge: empty sections show 'None in the chart'", async () => {
    const onlyPatient = chartWith([{ resource: patientResource }]);
    const panel = await openTab({ [`GET /cases/${CASE_ID}/chart`]: onlyPatient });
    for (const name of [/^insurance$/i, /^diagnoses$/i, /^medication orders$/i, /^notes$/i]) {
      const section = await chartSection(panel, name);
      expect(within(section).getByText("None in the chart")).toBeVisible();
    }
  });

  it("edge: a resource missing a field shows '—' and doesn't crash", async () => {
    const sparse = chartWith([
      { resource: { resourceType: "Patient", id: PATIENT_ID } },
      { resource: { resourceType: "Coverage", id: "cov-1", status: "active", payor: [{ display: "aetna" }] } },
      { resource: { resourceType: "Condition", id: "dx-1", code: { text: "Malignant neoplasm of sigmoid colon" } } },
      { resource: { resourceType: "MedicationRequest", id: "mr-1", medicationCodeableConcept: { text: "bevacizumab" } } },
    ]);
    const panel = await openTab({ [`GET /cases/${CASE_ID}/chart`]: sparse });
    const patient = await chartSection(panel, /^patient$/i);
    expect(within(patient).getAllByText("—").length).toBeGreaterThan(0);
    const insurance = await chartSection(panel, /^insurance$/i);
    expect(insurance).toHaveTextContent(/aetna/i);
    expect(within(insurance).getAllByText("—").length).toBeGreaterThan(0);
    const diagnoses = await chartSection(panel, /^diagnoses$/i);
    expect(diagnoses).toHaveTextContent("Malignant neoplasm of sigmoid colon");
    expect(within(diagnoses).getAllByText("—").length).toBeGreaterThan(0);
    const meds = await chartSection(panel, /^medication orders$/i);
    expect(meds).toHaveTextContent("bevacizumab");
    expect(within(meds).getAllByText("—").length).toBeGreaterThan(0);
    expect(panel.textContent).not.toMatch(/undefined|NaN/);
  });

  it("edge: a note whose data can't be decoded shows '(couldn't read this note)'", async () => {
    const broken = chartWith([
      { resource: patientResource },
      {
        resource: {
          resourceType: "DocumentReference",
          id: "note-bad",
          status: "current",
          type: { text: "oncology consult note" },
          content: [{ attachment: { contentType: "text/plain", data: "%%% not base64 %%%" } }],
        },
      },
    ]);
    const section = await chartSection(await openTab({ [`GET /cases/${CASE_ID}/chart`]: broken }), /^notes$/i);
    expect(within(section).getByText("(couldn't read this note)")).toBeVisible();
  });
});

// ---- AC6: raw view

describe("AC6: View raw FHIR shows the exact order and chart JSON", () => {
  it("hides the raw JSON until the toggle is used, then shows both documents", async () => {
    const panel = await openTab();
    await chartSection(panel, /^notes$/i);
    expect(within(panel).queryByText(/"resourceType":\s*"Bundle"/)).not.toBeInTheDocument();
    await userEvent.click(within(panel).getByText(/view raw fhir/i));
    expect(await within(panel).findByText(/"event_id":\s*"evt-demo-1"/)).toBeVisible();
    expect(within(panel).getByText(/"resourceType":\s*"Bundle"/)).toBeVisible();
    // the raw chart includes what the readable view only counts, and the note as stored (base64)
    expect(within(panel).getByText(new RegExp(RAW_ONLY))).toBeVisible();
    expect(within(panel).getByText(new RegExp(btoa(NOTE_TEXT).slice(0, 24)))).toBeVisible();
  });
});

// ---- Loading and errors

describe("loading and API errors", () => {
  it("shows 'Loading…' while the order and chart load", async () => {
    window.location.hash = `#/cases/${CASE_ID}`;
    const { fetchMock } = mockApi({
      "GET /health": health,
      "GET /users": users,
      "GET /simulation/scenarios": scenarios,
      ...routes(),
    });
    const answer = fetchMock.getMockImplementation()!;
    // the order and chart never answer; everything else does
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
        /\/cases\/[^/]+\/(order|chart)$/.test(new URL(String(input), "http://ui.test").pathname)
          ? new Promise<Response>(() => {})
          : answer(input, init),
      ),
    );
    render(<App />);
    await userEvent.click(await screen.findByRole("tab", { name: "Order & chart" }));
    expect(await within(screen.getByRole("tabpanel")).findAllByText("Loading…")).not.toHaveLength(0);
  });

  it("shows an error box when the chart can't be loaded", async () => {
    const panel = await openTab({
      [`GET /cases/${CASE_ID}/chart`]: reply(404, { detail: "patient chart not found" }),
    });
    expect(await within(panel).findByRole("alert")).toHaveTextContent("patient chart not found");
  });

  it("shows an error box when the order can't be loaded", async () => {
    const panel = await openTab({
      [`GET /cases/${CASE_ID}/order`]: reply(500, { detail: "the order store is down" }),
    });
    expect(await within(panel).findByRole("alert")).toHaveTextContent("the order store is down");
  });
});

// ---- Added after review (written by main-session Claude, not test-author)

describe("review follow-ups", () => {
  it("shows a timestamped onset and note date as the date only", async () => {
    const timed = chartWith([
      { resource: patientResource },
      {
        resource: {
          resourceType: "Condition",
          id: "dx-t",
          code: { text: "Malignant neoplasm of rectum" },
          onsetDateTime: "1990-03-03T15:21:09+00:00",
        },
      },
      {
        resource: {
          resourceType: "DocumentReference",
          id: "note-t",
          type: { text: "oncology progress note" },
          date: "2026-11-21T09:00:00+00:00",
          content: [{ attachment: { contentType: "text/plain", data: btoa(NOTE_TEXT) } }],
        },
      },
    ]);
    const panel = await openTab({ [`GET /cases/${CASE_ID}/chart`]: timed });
    const diagnoses = await chartSection(panel, /^diagnoses$/i);
    expect(diagnoses).toHaveTextContent("1990-03-03");
    expect(diagnoses).not.toHaveTextContent("15:21:09");
    const notes = await chartSection(panel, /^notes$/i);
    expect(notes).toHaveTextContent("2026-11-21");
    expect(notes).not.toHaveTextContent("09:00:00");
  });

  it("says which case a regimen change replaces", async () => {
    const change = { ...copy(ORDER), kind: "regimen_change", replaces_case_id: "case-seed-demo-5" };
    const region = await orderRegion(await openTab({ [`GET /cases/${CASE_ID}/order`]: change }));
    expect(await within(region).findByText(/replaces case case-seed-demo-5/)).toBeVisible();
  });
});
