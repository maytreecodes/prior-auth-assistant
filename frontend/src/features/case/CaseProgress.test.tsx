// Task 17: the progress panel shown on a case page while the case is New or Checking.
// "Now" is pinned by faking only Date, so React Query and Testing Library keep real timers.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SLOW_AFTER_MS, STUCK_AFTER_MS } from "@/config";
import { type Call, copy, reply } from "@/test/api-mock";
import auditReady from "@/test/fixtures/audit-ready.json";
import ready from "@/test/fixtures/case-ready.json";
import { renderApp } from "@/test/render";

const NOW = Date.parse("2026-11-30T15:51:00.000Z");
/** An ISO UTC timestamp `ms` before NOW (negative = after), in the API's microsecond format. */
const ago = (ms: number) => new Date(NOW - ms).toISOString().replace(/\.(\d{3})Z$/, ".$1000Z");

const STEP_LABELS = [
  "Read the chart",
  "Check insurance",
  "Split the order into drugs",
  "Check which drugs need PA",
  "Check the policy rules with the AI model",
  "Draft requests or notes",
];

const SLOW = /taking longer than usual/i;
const STUCK = /may be stuck/i;

function step(node: string, at: string) {
  return { ...copy(auditReady.steps[0]!), node, at };
}

function working(status: "NEW" | "CHECKING", updatedAt: string | null) {
  return { ...copy(ready), status, updated_at: updatedAt } as unknown as typeof ready;
}

function routes(body: typeof ready, steps: unknown = [], extra = {}) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps, human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
    ...extra,
  };
}

/** Wait until the audit trail has been read and the page has re-rendered with it. */
async function settled(calls: Call[], caseId: string) {
  await waitFor(() => expect(calls.some((call) => call.path === `/cases/${caseId}/audit`)).toBe(true));
  await new Promise((resolve) => setTimeout(resolve, 300));
}

const panel = () => screen.findByRole("region", { name: /progress/i });

type State = "done" | "current" | "to do";
/** Step state as a screen reader gets it: aria-current="step" on the current step,
 * "done" / "to do" in the text of the others. */
function stateOf(item: HTMLElement): State | "unclear" {
  const text = item.textContent ?? "";
  if (item.getAttribute("aria-current") === "step") return /\bdone\b/i.test(text) ? "unclear" : "current";
  if (/\bdone\b/i.test(text) && !/\bto do\b/i.test(text)) return "done";
  if (/\bto do\b/i.test(text) && !/\bdone\b/i.test(text)) return "to do";
  return "unclear";
}

/** The six steps in order, with their labels checked, mapped to their states. */
function stepStates(region: HTMLElement): State[] {
  const items = within(within(region).getByRole("list")).getAllByRole("listitem");
  expect(items).toHaveLength(STEP_LABELS.length);
  items.forEach((item, i) => expect(item).toHaveTextContent(STEP_LABELS[i]!));
  return items.map(stateOf) as State[];
}

async function expectStates(expected: State[]) {
  const region = await panel();
  await waitFor(() => expect(stepStates(region)).toEqual(expected));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Task 17 thresholds in config", () => {
  it("test_ac3_ac4_thresholds_are_config_numbers_slow_before_stuck", () => {
    expect(typeof SLOW_AFTER_MS).toBe("number");
    expect(typeof STUCK_AFTER_MS).toBe("number");
    expect(SLOW_AFTER_MS).toBeGreaterThan(0);
    expect(STUCK_AFTER_MS).toBeGreaterThan(SLOW_AFTER_MS);
  });
});

describe("Task 17 AC1: elapsed time in New or Checking", () => {
  it("test_ac1_checking_case_shows_elapsed_m_ss_from_updated_at", async () => {
    const c = working("CHECKING", ago(42_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b0:42\b/));
  });

  it("test_ac1_new_case_shows_elapsed_time_too", async () => {
    const c = working("NEW", ago(65_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b1:05\b/));
  });

  it("test_ac1_timer_ticks_every_second", async () => {
    const c = working("CHECKING", ago(42_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b0:42\b/));
    vi.setSystemTime(NOW + 1_000);
    await waitFor(() => expect(region).toHaveTextContent(/\b0:43\b/), { timeout: 2_500 });
    vi.setSystemTime(NOW + 2_000);
    await waitFor(() => expect(region).toHaveTextContent(/\b0:44\b/), { timeout: 2_500 });
  });

  it("test_ac1_reads_the_api_offset_format_too", async () => {
    const c = working("CHECKING", "2026-11-30T15:50:18+00:00");
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b0:42\b/));
  });

  it("test_edge_missing_updated_at_shows_no_timer_and_does_not_crash", async () => {
    const c = working("CHECKING", null);
    const { calls } = renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await settled(calls, c.id);
    expect(screen.getByRole("region", { name: /progress/i })).toBe(region);
    expect(region).not.toHaveTextContent(/\d+:\d\d/);
    expect(region).not.toHaveTextContent(/NaN|undefined|null/);
  });

  it("test_edge_unparseable_updated_at_shows_no_timer_and_does_not_crash", async () => {
    const c = working("CHECKING", "not-a-date");
    const { calls } = renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await settled(calls, c.id);
    expect(screen.getByRole("region", { name: /progress/i })).toBe(region);
    expect(region).not.toHaveTextContent(/\d+:\d\d/);
    expect(region).not.toHaveTextContent(/NaN|Invalid/);
  });

  it("test_edge_clock_behind_server_shows_0_00_not_negative", async () => {
    const c = working("CHECKING", ago(-30_000)); // the server's time is 30 s ahead of this browser
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b0:00\b/));
    expect(region).not.toHaveTextContent(/-\s*\d/);
  });
});

describe("Task 17 AC2: step list", () => {
  const T0 = 60_000; // the case went into Checking 60 s ago
  const at = (secondsAfterT0: number) => ago(T0 - secondsAfterT0 * 1000);

  it("test_ac2_lists_the_six_steps_in_order_with_done_current_and_to_do", async () => {
    const c = working("CHECKING", ago(T0));
    renderApp(`#/cases/${c.id}`, routes(c, [step("load_chart", at(1)), step("eligibility", at(2))]));
    await expectStates(["done", "done", "current", "to do", "to do", "to do"]);
  });

  it("test_ac2_everything_up_to_the_furthest_recorded_step_is_done", async () => {
    const c = working("CHECKING", ago(T0));
    renderApp(`#/cases/${c.id}`, routes(c, [step("load_chart", at(1)), step("pa_requirements", at(3))]));
    await expectStates(["done", "done", "done", "done", "current", "to do"]);
  });

  it("test_ac2_evaluate_criteria_stays_current_until_a_later_step_is_recorded", async () => {
    const c = working("CHECKING", ago(T0));
    renderApp(
      `#/cases/${c.id}`,
      routes(c, [
        step("load_chart", at(1)),
        step("eligibility", at(2)),
        step("split_regimen", at(3)),
        step("pa_requirements", at(4)),
        step("evaluate_criteria", at(20)), // first PA drug done; a second may still be running
      ]),
    );
    await expectStates(["done", "done", "done", "done", "current", "to do"]);
  });

  it("test_ac2_any_draft_step_marks_the_ai_step_done", async () => {
    const c = working("CHECKING", ago(T0));
    renderApp(
      `#/cases/${c.id}`,
      routes(c, [
        step("load_chart", at(1)),
        step("eligibility", at(2)),
        step("split_regimen", at(3)),
        step("pa_requirements", at(4)),
        step("evaluate_criteria", at(20)),
        step("evaluate_criteria", at(40)),
        step("draft_care_team_note", at(45)),
      ]),
    );
    await expectStates(["done", "done", "done", "done", "done", "done"]);
  });

  it("test_ac2_audit_trail_is_re_read_while_the_case_is_working", async () => {
    const c = working("CHECKING", ago(T0));
    let reads = 0;
    renderApp(
      `#/cases/${c.id}`,
      routes(c, [], {
        [`GET /cases/${c.id}/audit`]: () => {
          reads += 1;
          const steps = reads === 1 ? [step("load_chart", at(1))] : [step("load_chart", at(1)), step("eligibility", at(2)), step("split_regimen", at(3))];
          return { transitions: [], steps, human_actions: [] };
        },
      }),
    );
    await expectStates(["done", "current", "to do", "to do", "to do", "to do"]);
    await waitFor(() => expect(reads).toBeGreaterThan(1), { timeout: 3_000 });
    await expectStates(["done", "done", "done", "current", "to do", "to do"]);
  });

  it("test_edge_new_case_has_no_steps_first_is_current_and_says_waiting_for_the_background_service", async () => {
    const c = working("NEW", ago(5_000));
    renderApp(`#/cases/${c.id}`, routes(c, []));
    await expectStates(["current", "to do", "to do", "to do", "to do", "to do"]);
    expect(await panel()).toHaveTextContent(/waiting for the background service/i); // Task 24 AC10
  });

  it("test_edge_steps_recorded_before_updated_at_are_ignored", async () => {
    // An earlier run got all the way to the AI step; the case was then re-checked 60 s ago.
    const c = working("CHECKING", ago(T0));
    renderApp(
      `#/cases/${c.id}`,
      routes(c, [
        step("load_chart", ago(T0 + 120_000)),
        step("eligibility", ago(T0 + 119_000)),
        step("split_regimen", ago(T0 + 118_000)),
        step("pa_requirements", ago(T0 + 117_000)),
        step("evaluate_criteria", ago(T0 + 100_000)),
        step("draft_doc_request", ago(T0 + 90_000)),
        step("load_chart", at(1)),
      ]),
    );
    await expectStates(["done", "current", "to do", "to do", "to do", "to do"]);
  });

  it("test_edge_unknown_step_names_are_ignored", async () => {
    const c = working("CHECKING", ago(T0));
    renderApp(
      `#/cases/${c.id}`,
      routes(c, [step("load_chart", at(1)), step("mystery_node", at(5)), step("", at(6))]),
    );
    await expectStates(["done", "current", "to do", "to do", "to do", "to do"]);
    expect(await panel()).not.toHaveTextContent(/mystery_node/);
  });

  it("test_edge_audit_request_fails_timer_and_notice_still_show_without_step_list", async () => {
    const c = working("CHECKING", ago(SLOW_AFTER_MS + 5_000));
    const { calls } = renderApp(
      `#/cases/${c.id}`,
      routes(c, [], { [`GET /cases/${c.id}/audit`]: reply(500, { detail: "database is down" }) }),
    );
    const region = await panel();
    await settled(calls, c.id);
    const seconds = Math.floor((SLOW_AFTER_MS + 5_000) / 1000);
    const elapsed = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    await waitFor(() => expect(region).toHaveTextContent(new RegExp(`\\b${elapsed}\\b`)));
    expect(region).toHaveTextContent(SLOW);
    expect(within(region).queryByRole("list")).not.toBeInTheDocument();
  });
});

describe("Task 17 AC3: slow notice", () => {
  it("test_ac3_after_slow_threshold_says_taking_longer_free_model_1_to_3_minutes_updates_by_itself", async () => {
    const c = working("CHECKING", ago(SLOW_AFTER_MS + 5_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(SLOW));
    expect(region).toHaveTextContent(/free model/i);
    expect(region).toHaveTextContent(/1\s*[–-]\s*3 minutes/i);
    expect(region).toHaveTextContent(/updates by itself/i);
    expect(region).not.toHaveTextContent(STUCK);
  });

  it("test_ac3_no_slow_notice_before_threshold", async () => {
    const c = working("CHECKING", ago(5_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(/\b0:05\b/));
    expect(region).not.toHaveTextContent(SLOW);
    expect(region).not.toHaveTextContent(STUCK);
  });

  it("test_edge_slow_threshold_is_exclusive", async () => {
    const c = working("CHECKING", ago(SLOW_AFTER_MS));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    const s = SLOW_AFTER_MS / 1000;
    await waitFor(() => expect(region).toHaveTextContent(new RegExp(`\\b${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}\\b`)));
    expect(region).not.toHaveTextContent(SLOW);
  });

  it("test_ac3_notice_appears_once_the_case_crosses_the_threshold", async () => {
    const c = working("CHECKING", ago(SLOW_AFTER_MS - 1_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(within(region).getByRole("list")).toBeInTheDocument());
    expect(region).not.toHaveTextContent(SLOW);
    vi.setSystemTime(NOW + 2_000);
    await waitFor(() => expect(region).toHaveTextContent(SLOW), { timeout: 2_500 });
  });
});

describe("Task 17 AC4: stuck warning", () => {
  it("test_ac4_after_stuck_threshold_warns_may_be_stuck_and_to_check_the_background_service", async () => {
    const c = working("CHECKING", ago(STUCK_AFTER_MS + 1_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(STUCK));
    expect(region).toHaveTextContent(/background service/i); // Task 24 AC10: "worker" became "the background service"
    expect(region).toHaveTextContent(/running/i);
  });

  it("test_edge_stuck_threshold_is_exclusive", async () => {
    const c = working("CHECKING", ago(STUCK_AFTER_MS));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(SLOW));
    expect(region).not.toHaveTextContent(STUCK);
  });

  it("test_ac4_new_case_waiting_too_long_also_warns", async () => {
    const c = working("NEW", ago(STUCK_AFTER_MS + 1_000));
    renderApp(`#/cases/${c.id}`, routes(c));
    const region = await panel();
    await waitFor(() => expect(region).toHaveTextContent(STUCK));
    expect(region).toHaveTextContent(/background service/i); // Task 24 AC10
  });
});

describe("Task 17 AC6: done", () => {
  it("test_ac6_panel_disappears_and_case_details_show_when_the_case_leaves_checking", async () => {
    const c = working("CHECKING", ago(42_000));
    let reads = 0;
    renderApp(`#/cases/${c.id}`, routes(c, [], { [`GET /cases/${c.id}`]: () => (++reads <= 2 ? c : ready) }));
    await panel();
    expect(await screen.findByRole("region", { name: /Keytruda/ }, { timeout: 3_000 })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /progress/i })).not.toBeInTheDocument();
  });

  it("test_ac6_finished_case_shows_no_progress_panel", async () => {
    renderApp(`#/cases/${ready.id}`, routes(ready));
    await screen.findByRole("region", { name: /Keytruda/ });
    expect(screen.queryByRole("region", { name: /progress/i })).not.toBeInTheDocument();
  });
});
