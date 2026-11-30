import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy, reply } from "@/test/api-mock";
import auditReady from "@/test/fixtures/audit-ready.json";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import drift from "@/test/fixtures/case-drift.json";
import needsDocs from "@/test/fixtures/case-needs-docs.json";
import ready from "@/test/fixtures/case-ready.json";
import outboxDrift from "@/test/fixtures/outbox-drift.json";
import outboxDocs from "@/test/fixtures/outbox-needs-docs.json";
import { renderApp } from "@/test/render";

const PLAN_NOTE = ready.plan_note; // recorded from the API (FR-12)

function caseRoutes(body: { id: string; [key: string]: unknown }, extra = {}) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
    ...extra,
  };
}

const approveButton = () => screen.getByRole("button", { name: /approve and hand off/i });

describe("case detail", () => {
  it("shows per-drug 'PA needed?' with the cited PA list", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    const keytruda = await screen.findByRole("region", { name: /Keytruda/ });
    expect(within(keytruda).getByText("PA needed?")).toBeInTheDocument();
    expect(within(keytruda).getByText("Yes")).toBeInTheDocument();
    expect(within(keytruda).getByText(/PD1\/PDL1 drugs \(precertification required/)).toBeInTheDocument();
    expect(within(keytruda).getByText(/p\. 31/)).toBeInTheDocument();
    const carboplatin = screen.getByRole("region", { name: /carboplatin/ });
    expect(within(carboplatin).getByText("No")).toBeInTheDocument();
    expect(within(carboplatin).getByText(/Not on the Aetna precertification list/)).toBeInTheDocument();
  });

  it("cites the policy section, version and as-of date and the chart evidence for each criterion", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    const item = await screen.findByRole("listitem", { name: /II\.U\.1-stage/ });
    expect(within(item).getByText("Met")).toBeInTheDocument();
    expect(within(item).getByText(/Criteria for Initial Approval, II\.U\.1/)).toBeInTheDocument();
    expect(within(item).getByText(/last review 10\/27\/2026/)).toBeInTheDocument();
    expect(within(item).getByText(/as of 2026-11-29/)).toBeInTheDocument();
    expect(within(item).getByText(/Stage IV \(metastatic\)/)).toBeInTheDocument();
  });

  it("shows the plan-in-program note (FR-12)", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    expect(await screen.findByText(PLAN_NOTE)).toBeInTheDocument();
  });

  it("enables approval for a complete case with reviewed criteria", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(approveButton()).toBeEnabled();
  });

  it("keeps approval disabled until every NCCN box is ticked", async () => {
    const confirmed = copy(afterDrift);
    for (const d of confirmed.drugs)
      for (const r of d.results)
        if (r.status === "met_fda_stand_in") Object.assign(r, { nccn_confirmed_by: "maitri" });
    confirmed.unconfirmed_stand_ins = 0;
    let current: typeof afterDrift = afterDrift;
    const { calls } = renderApp(
      `#/cases/${afterDrift.id}`,
      caseRoutes(afterDrift, {
        [`GET /cases/${afterDrift.id}`]: () => ({ ...current, plan_note: PLAN_NOTE }),
        [`POST /cases/${afterDrift.id}/nccn-confirmations`]: () => {
          current = confirmed;
          return { status: "confirmed" };
        },
      }),
    );
    const box = await screen.findByRole("checkbox", { name: /confirmed in NCCN/i });
    expect(approveButton()).toBeDisabled();
    expect(screen.getByText(/1 FDA-label stand-in needs its NCCN check/i)).toBeInTheDocument();
    await userEvent.click(box);
    await waitFor(() => expect(approveButton()).toBeEnabled());
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ result_id: expect.any(Number) });
    expect(post?.headers["x-acting-user"]).toBe("maitri");
  });

  it("disables approval for a case that used unreviewed criteria", async () => {
    const unreviewed = { ...copy(ready), used_unreviewed_criteria: true };
    renderApp(`#/cases/${ready.id}`, caseRoutes(unreviewed));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(approveButton()).toBeDisabled();
    expect(screen.getByText(/unreviewed criteria.*can't be handed off/i)).toBeInTheDocument();
  });

  it("hands off with the acting user and shows the CoverMyMeds reference", async () => {
    // After the POST the case re-reads as SUBMITTED, as the real API does; the reference comes
    // from the audit trail's approve_handoff action, so it stays visible after the hand-off.
    let submitted = false;
    const { calls } = renderApp(
      `#/cases/${ready.id}`,
      caseRoutes(ready, {
        [`GET /cases/${ready.id}`]: () => (submitted ? { ...ready, status: "SUBMITTED" } : ready),
        [`GET /cases/${ready.id}/audit`]: () => ({
          transitions: [],
          steps: [],
          human_actions: submitted
            ? [{ actor: "maitri", action: "approve_handoff", details: { reference: "CMM-MOCK-1" }, at: "2026-11-29T12:00:00+00:00" }]
            : [],
        }),
        [`POST /cases/${ready.id}/approve-handoff`]: () => {
          submitted = true;
          return { status: "SUBMITTED", reference: "CMM-MOCK-1" };
        },
      }),
    );
    await screen.findByRole("region", { name: /Keytruda/ });
    await userEvent.click(approveButton());
    expect(await screen.findByText(/CMM-MOCK-1/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /insurer approves/i })).toBeInTheDocument();
    const post = calls.find((c) => c.path.endsWith("/approve-handoff"));
    expect(post?.headers["x-acting-user"]).toBe("maitri");
  });

  it("shows a refused action's reason, not a crash", async () => {
    renderApp(
      `#/cases/${ready.id}`,
      caseRoutes(ready, {
        [`POST /cases/${ready.id}/approve-handoff`]: reply(409, { detail: "not every result is met" }),
      }),
    );
    await screen.findByRole("region", { name: /Keytruda/ });
    await userEvent.click(approveButton());
    expect(await screen.findByRole("alert")).toHaveTextContent("not every result is met");
  });

  it("shows the document request draft in the Outbox tab with a Send button", async () => {
    const { calls } = renderApp(
      `#/cases/${needsDocs.id}`,
      caseRoutes(needsDocs, {
        [`GET /cases/${needsDocs.id}/outbox`]: outboxDocs,
        [`POST /outbox/${outboxDocs[0]!.id}/send`]: { status: "sent" },
      }),
    );
    await userEvent.click(await screen.findByRole("tab", { name: /outbox/i }));
    expect(await screen.findByText("MSI result needed")).toBeInTheDocument();
    expect(screen.getByText(/outside lab/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() => expect(calls.some((c) => c.path === `/outbox/${outboxDocs[0]!.id}/send`)).toBe(true));
  });

  it("shows the drift reason with the plan's quote and the alert", async () => {
    renderApp(`#/cases/${drift.id}`, caseRoutes(drift, { [`GET /cases/${drift.id}/outbox`]: outboxDrift }));
    // in the case's reasons and in the coordinator's alert in the Outbox
    await waitFor(() => expect(screen.getAllByText(/will require new authorization/)).toHaveLength(2));
    expect(screen.getAllByText(/Drift: new authorization needed/).length).toBeGreaterThan(0);
  });

  it("lists the agent's steps in the Audit trail tab", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready, { [`GET /cases/${ready.id}/audit`]: auditReady }));
    await userEvent.click(await screen.findByRole("tab", { name: /audit trail/i }));
    expect(await screen.findByText("evaluate_criteria")).toBeInTheDocument();
    expect(screen.getAllByText(/criterion_eval v2/).length).toBeGreaterThan(0);
    expect(screen.getByText(/CHECKING → READY_FOR_REVIEW/)).toBeInTheDocument();
  });

  it("says 'Case not found' for an unknown case", async () => {
    renderApp("#/cases/nope", { "GET /cases/nope": reply(404, { detail: "case not found" }) });
    expect(await screen.findByRole("alert")).toHaveTextContent(/case not found/i);
  });

  it("polls a CHECKING case until it settles", async () => {
    const checking = { ...copy(ready), status: "CHECKING", drugs: [] };
    let n = 0;
    renderApp(
      `#/cases/${ready.id}`,
      caseRoutes(ready, {
        [`GET /cases/${ready.id}`]: () => ({ ...(++n < 3 ? checking : ready), plan_note: PLAN_NOTE }),
      }),
    );
    expect(await screen.findByText(/checking the chart and the policy/i)).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: /Keytruda/ }, { timeout: 3000 })).toBeInTheDocument();
    expect(n).toBeGreaterThanOrEqual(3);
  });

  it.each([
    [true, "Yes"],
    [false, "No"],
    [null, "Unknown"],
  ])("shows the plan-in-program flag (%s → %s) next to the note (FR-12)", async (flag, shown) => {
    renderApp(`#/cases/${ready.id}`, caseRoutes({ ...copy(ready), plan_in_program: flag }));
    const fact = await screen.findByText("Plan in program");
    expect(fact.nextElementSibling).toHaveTextContent(shown);
  });

  it("shows no insurer-decision buttons on a pended case (only resubmission leaves PENDED)", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes({ ...copy(ready), status: "PENDED" }));
    expect(await screen.findByText(/asked for more information/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /insurer/i })).not.toBeInTheDocument();
  });

  it("keeps approval disabled when a drug that needs PA has no verified results", async () => {
    const unresolved = copy(ready);
    unresolved.drugs = unresolved.drugs.map((d) => (d.pa_required ? { ...d, results: [] } : d));
    renderApp(`#/cases/${ready.id}`, caseRoutes(unresolved));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(approveButton()).toBeDisabled();
    expect(screen.getByText(/Keytruda: no verified criteria results/)).toBeInTheDocument();
  });

  it("keeps approval disabled when a criterion isn't met or an exclusion applies", async () => {
    const notMet = copy(ready);
    const results = notMet.drugs[2]!.results;
    results[0]!.status = "missing_evidence";
    results[3]!.status = "met"; // the exclusion applies
    renderApp(`#/cases/${ready.id}`, caseRoutes(notMet));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(approveButton()).toBeDisabled();
    expect(screen.getByText(/II\.U\.1-stage is missing evidence/)).toBeInTheDocument();
    expect(screen.getByText(/exclusion I\.B applies/)).toBeInTheDocument();
  });

  it("refreshes the Outbox when a checking case settles", async () => {
    const checking = { ...copy(needsDocs), status: "CHECKING", drugs: [] };
    let settled = false;
    let n = 0;
    renderApp(
      `#/cases/${needsDocs.id}`,
      caseRoutes(needsDocs, {
        [`GET /cases/${needsDocs.id}`]: () => {
          settled = ++n >= 3;
          return settled ? needsDocs : checking;
        },
        [`GET /cases/${needsDocs.id}/outbox`]: () => (settled ? outboxDocs : []),
      }),
    );
    expect(await screen.findByText(/nothing to send/i)).toBeInTheDocument();
    expect(await screen.findByText("MSI result needed", {}, { timeout: 3000 })).toBeInTheDocument();
  });
});
