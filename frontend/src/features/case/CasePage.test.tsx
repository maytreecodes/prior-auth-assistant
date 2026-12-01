import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { copy, reply } from "@/test/api-mock";
import auditReady from "@/test/fixtures/audit-ready.json";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import avastin from "@/test/fixtures/case-avastin.json";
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
    expect(within(keytruda).getByText("Does this plan need approval for this drug?")).toBeInTheDocument();
    expect(within(keytruda).getByText("Yes")).toBeInTheDocument();
    // Task 21: the PA-list citation sits under "Show proof".
    await userEvent.click(within(keytruda).getByRole("button", { name: /show proof: approval list/i }));
    expect(within(keytruda).getByText(/PD1\/PDL1 drugs \(precertification required/)).toBeInTheDocument();
    expect(within(keytruda).getByText(/p\. 31/)).toBeInTheDocument();
    const carboplatin = screen.getByRole("region", { name: /carboplatin/ });
    expect(within(carboplatin).getByText("No")).toBeInTheDocument();
    await userEvent.click(within(carboplatin).getByRole("button", { name: /show proof: approval list/i }));
    expect(within(carboplatin).getByText(/Not on the Aetna precertification list/)).toBeInTheDocument();
  });

  it("cites the policy section, version and as-of date and the chart evidence for each criterion", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    const item = await screen.findByRole("listitem", { name: /II\.U\.1-stage/ });
    expect(within(item).getByText("Meets the rule")).toBeInTheDocument();
    // Task 21: the citation and chart evidence sit under "Show proof".
    await userEvent.click(within(item).getByRole("button", { name: /show proof/i }));
    expect(within(item).getByText(/Criteria for Initial Approval, II\.U\.1/)).toBeInTheDocument();
    // Task 8 AC9: version and as-of date come from the cited document's source-register row.
    const stage = ready.drugs.flatMap((d) => d.results).find((r) => r.criterion_id === "II.U.1-stage")!;
    expect(within(item).getByText(new RegExp(stage.policy_citation!.version!))).toBeInTheDocument();
    expect(within(item).getByText(new RegExp(`as of ${stage.policy_citation!.as_of}`))).toBeInTheDocument();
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
    // Task 24 AC9: plain step names and status words; the prompt version sits under "Technical details".
    const step = (await screen.findByText("Checked the policy rules")).closest("li")!;
    await userEvent.click(within(step).getByText(/technical details/i));
    expect(within(step).getAllByText(/criterion_eval v3/).length).toBeGreaterThan(0); // Task 8 AC10
    expect(screen.getByText(/Checking → Ready for review/)).toBeInTheDocument();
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
    // Task 24 AC3: a blocker names the rule by its plain label and verdict words, never its ID.
    const blockers = screen.getAllByRole("listitem").map((li) => li.textContent ?? "");
    expect(blockers.some((b) => b.includes(`Keytruda: ${results[0]!.plain_label}: Information missing`))).toBe(true);
    expect(blockers.some((b) => b.includes(`Keytruda: ${results[3]!.plain_label}: Rules this out`))).toBe(true);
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


describe("resubmit a pended case (AC12)", () => {
  const pended = { ...copy(ready), status: "PENDED" };
  const infoBox = () => screen.getByRole("textbox", { name: /information for the insurer/i });
  const resubmitButton = () => screen.getByRole("button", { name: /resubmit/i });

  it("shows Resubmit with a required 'Information for the insurer' box, and no Approve", async () => {
    renderApp(`#/cases/${pended.id}`, caseRoutes(pended));
    expect(await screen.findByRole("textbox", { name: /information for the insurer/i })).toBeRequired();
    expect(resubmitButton()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve and hand off/i })).not.toBeInTheDocument();
  });

  it("keeps Resubmit disabled while the information is blank or only spaces", async () => {
    renderApp(`#/cases/${pended.id}`, caseRoutes(pended));
    await screen.findByRole("textbox", { name: /information for the insurer/i });
    expect(resubmitButton()).toBeDisabled();
    await userEvent.type(infoBox(), "   ");
    expect(resubmitButton()).toBeDisabled();
    await userEvent.type(infoBox(), "Pathology addendum attached.");
    expect(resubmitButton()).toBeEnabled();
  });

  it("posts the information with the acting user and shows the new reference", async () => {
    let resubmitted = false;
    const { calls } = renderApp(
      `#/cases/${pended.id}`,
      caseRoutes(pended, {
        [`GET /cases/${pended.id}`]: () => (resubmitted ? { ...pended, status: "SUBMITTED" } : pended),
        [`GET /cases/${pended.id}/audit`]: () => ({
          transitions: [],
          steps: [],
          human_actions: resubmitted
            ? [{ actor: "maitri", action: "resubmit", details: { reference: "CMM-MOCK-2" }, at: "2026-11-30T12:00:00+00:00" }]
            : [],
        }),
        [`POST /cases/${pended.id}/resubmit`]: () => {
          resubmitted = true;
          return { status: "SUBMITTED", reference: "CMM-MOCK-2" };
        },
      }),
    );
    await userEvent.type(
      await screen.findByRole("textbox", { name: /information for the insurer/i }),
      "Pathology addendum attached.",
    );
    await userEvent.click(resubmitButton());
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resubmit"))).toBe(true));
    const post = calls.find((c) => c.path === `/cases/${pended.id}/resubmit`);
    expect(post?.method).toBe("POST");
    expect(post?.body).toEqual({ additional_information: "Pathology addendum attached." });
    expect(post?.headers["x-acting-user"]).toBe("maitri");
    expect(await screen.findByText(/CMM-MOCK-2/)).toBeInTheDocument();
  });

  it("shows a refused resubmission's reason, not a crash", async () => {
    renderApp(
      `#/cases/${pended.id}`,
      caseRoutes(pended, {
        [`POST /cases/${pended.id}/resubmit`]: reply(409, { detail: "1 FDA-label stand-in needs its NCCN check" }),
      }),
    );
    await userEvent.type(
      await screen.findByRole("textbox", { name: /information for the insurer/i }),
      "More details.",
    );
    await userEvent.click(resubmitButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(/NCCN check/);
  });

  it("shows Approve, not Resubmit, on a Ready-for-review case", async () => {
    renderApp(`#/cases/${ready.id}`, caseRoutes(ready));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(approveButton()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /resubmit/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /information for the insurer/i })).not.toBeInTheDocument();
  });
});

describe("criterion cautions (AC13)", () => {
  // Task 34 AC7: G03 Avastin, whose preferred-product rules carry the reviewer's caution.
  const withCaution = avastin.drugs.flatMap((d) => d.results).find((r) => r.caution)!;
  const withoutCaution = avastin.drugs.flatMap((d) => d.results).find((r) => !r.caution)!;

  it("shows a result's caution next to it, labelled as the reviewer's note", async () => {
    renderApp(`#/cases/${avastin.id}`, caseRoutes(avastin));
    const item = await screen.findByRole("listitem", { name: new RegExp(withCaution.criterion_id) });
    expect(within(item).getByText(withCaution.caution!, { exact: false })).toBeInTheDocument();
    expect(within(item).getByText(/reviewer's note/i)).toBeInTheDocument();
  });

  it("shows nothing extra for a result without a caution", async () => {
    renderApp(`#/cases/${avastin.id}`, caseRoutes(avastin));
    const item = await screen.findByRole("listitem", { name: new RegExp(withoutCaution.criterion_id) });
    expect(within(item).queryByText(/reviewer's note/i)).not.toBeInTheDocument();
  });

  it("shows a caution on a derived Not met result too", async () => {
    const notMet = copy(ready);
    const target = notMet.drugs[2]!.results[0]!;
    Object.assign(target, { status: "not_met", caution: "Synthetic reviewer caution for this result." });
    renderApp(`#/cases/${ready.id}`, caseRoutes(notMet));
    const item = await screen.findByRole("listitem", { name: new RegExp(target.criterion_id) });
    expect(within(item).getByText(/Synthetic reviewer caution for this result\./)).toBeInTheDocument();
    expect(within(item).getByText(/reviewer's note/i)).toBeInTheDocument();
  });
});
