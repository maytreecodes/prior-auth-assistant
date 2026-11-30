import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copy, reply } from "@/test/api-mock";
import queue from "@/test/fixtures/queue.json";
import { renderApp } from "@/test/render";

const demo1 = queue.find((c) => c.products.includes("Keytruda") && c.status === "READY_FOR_REVIEW")!;
// The committed criteria are signed off, so no recorded case used unreviewed ones:
// derive one (the demo switch's tagging path, D14).
const needsDocs = queue.find((c) => c.status === "NEEDS_DOCS")!;
const withUnreviewed = copy(queue).map((c) =>
  c.id === needsDocs.id ? { ...c, used_unreviewed_criteria: true } : c,
);
const rowName = (id: string) => new RegExp(id);

describe("work queue", () => {
  it("shows status, insurer, drugs and confidence for each case", async () => {
    renderApp("#/", { "GET /cases": queue });
    const row = await screen.findByRole("row", { name: rowName(demo1.id) });
    expect(within(row).getByText("Ready for review")).toBeInTheDocument();
    expect(within(row).getByText("Aetna")).toBeInTheDocument();
    expect(within(row).getByText("carboplatin, pemetrexed, Keytruda")).toBeInTheDocument();
    expect(within(row).getByText(/Medium/)).toBeInTheDocument();
    expect(within(row).getByText(/60%/)).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(queue.length + 1); // + header row
  });

  it("marks a case that used unreviewed criteria", async () => {
    renderApp("#/", { "GET /cases": withUnreviewed });
    const row = await screen.findByRole("row", { name: rowName(needsDocs.id) });
    expect(within(row).getByText("Needs documents")).toBeInTheDocument();
    expect(within(row).getByText(/unreviewed criteria/i)).toBeInTheDocument();
    const normal = screen.getByRole("row", { name: rowName(demo1.id) });
    expect(within(normal).queryByText(/unreviewed criteria/i)).not.toBeInTheDocument();
  });

  it("shows a case with no confidence yet as a dash, not 'null'", async () => {
    renderApp("#/", { "GET /cases": queue });
    const row = await screen.findByRole("row", { name: /case-seed-g6-keytruda-to-qlex/ });
    expect(within(row).queryByText(/null|NaN/)).not.toBeInTheDocument();
    expect(within(row).getByText("Approved by insurer")).toBeInTheDocument();
  });

  it("shows an empty state, not a blank page, when there are no cases", async () => {
    renderApp("#/", { "GET /cases": [] });
    expect(await screen.findByText(/no cases yet/i)).toBeInTheDocument();
    expect(screen.getByText(/simulate ehr order/i, { selector: "p *, p" })).toBeInTheDocument();
  });

  it("shows an error message, not a crash, when the API fails", async () => {
    renderApp("#/", { "GET /cases": reply(500, { detail: "database is down" }) });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/couldn't load the work queue/i);
    expect(alert).toHaveTextContent("database is down");
  });

  it("keeps polling while a case is still being checked", async () => {
    const checking = copy(queue).map((c, i) => (i === 0 ? { ...c, status: "CHECKING" } : c));
    let calls = 0;
    renderApp("#/", {
      "GET /cases": () => (++calls === 1 ? checking : queue),
    });
    const row = await screen.findByRole("row", { name: rowName(queue[0]!.id) });
    expect(within(row).getByText("Checking")).toBeInTheDocument();
    expect(await within(row).findByText("Ready for review", {}, { timeout: 2000 })).toBeInTheDocument();
  });
});
