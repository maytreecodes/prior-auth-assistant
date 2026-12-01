// Task 24 AC4, AC5 and the developer-text sweep on the work queue: the Case column shows the short
// reference, the plan shows by its registry name, and no internal ID is readable on the page.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import queue from "@/test/fixtures/queue.json";
import { renderApp } from "@/test/render";
import { developerReferences, visibleText } from "@/test/visible-text";

const demo1 = queue.find((c) => c.products.includes("Keytruda") && c.status === "READY_FOR_REVIEW")!;
const caseCell = (row: HTMLElement) => within(row).getAllByRole("cell")[0]!;
const insurerCell = (row: HTMLElement) => within(row).getAllByRole("cell")[2]!;
const rowOf = (id: string) => screen.findByRole("row", { name: new RegExp(id) });

describe("AC4: the queue's Case column shows the short reference", () => {
  it("test_ac4_case_column_shows_the_reference_not_the_id", async () => {
    renderApp("#/", { "GET /cases": queue });
    const row = await rowOf(demo1.id);
    const expected = demo1.id.replace(/^case-/, "").toUpperCase();
    expect(caseCell(row)).toHaveTextContent(expected);
    expect(caseCell(row)).not.toHaveTextContent(demo1.id);
    expect(within(caseCell(row)).getByRole("link")).toHaveAttribute("href", `#/cases/${demo1.id}`);
  });

  it("test_ac4_seeded_case_reference_keeps_its_words", async () => {
    renderApp("#/", { "GET /cases": queue });
    const row = await rowOf("case-seed-demo-5");
    expect(caseCell(row)).toHaveTextContent("SEED-DEMO-5");
    expect(caseCell(row)).not.toHaveTextContent("case-seed-demo-5");
  });

  it("test_edge_case_id_without_the_prefix_is_the_whole_id_in_upper_case", async () => {
    const items = copy(queue).map((c, i) => (i === 0 ? { ...c, id: "abc123def456" } : c));
    renderApp("#/", { "GET /cases": items });
    const row = await rowOf("abc123def456");
    expect(caseCell(row)).toHaveTextContent("ABC123DEF456");
  });
});

describe("AC5: the queue shows the plan by its registry name", () => {
  it("test_ac5_plan_shows_its_name", async () => {
    renderApp("#/", { "GET /cases": queue });
    const row = await rowOf(demo1.id);
    expect(insurerCell(row)).toHaveTextContent("Aetna Commercial");
    expect(insurerCell(row)).not.toHaveTextContent("aetna-commercial");
  });

  it("test_edge_unknown_plan_shows_its_id", async () => {
    const items = copy(queue).map((c) => (c.id === demo1.id ? { ...c, plan_name: null } : c));
    renderApp("#/", { "GET /cases": items });
    const row = await rowOf(demo1.id);
    expect(insurerCell(row)).toHaveTextContent("aetna-commercial");
  });

  it("test_edge_null_plan_shows_a_dash", async () => {
    const items = copy(queue).map((c) => (c.id === demo1.id ? { ...c, plan_id: null, plan_name: null } : c));
    renderApp("#/", { "GET /cases": items });
    const row = await rowOf(demo1.id);
    expect(insurerCell(row)).toHaveTextContent("—");
    expect(insurerCell(row)).not.toHaveTextContent(/null|undefined/);
  });
});

describe("edge: no developer text on the work queue", () => {
  it("test_edge_queue_shows_no_case_id_uuid_or_document_id", async () => {
    renderApp("#/", { "GET /cases": queue });
    await rowOf(demo1.id);
    const found = developerReferences(visibleText());
    expect(found, found.join("; ")).toEqual([]);
  });
});
