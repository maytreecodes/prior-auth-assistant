// Task 35 AC4: the Coverage page marks a plan × drug whose rules were reviewed against a different
// policy version than the registry now records (`version_changed` / `reviewed_version` from
// GET /registry/coverage). Synthetic rows built from the recorded coverage fixture.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import coverage from "@/test/fixtures/coverage.json";
import { renderApp } from "@/test/render";
import { visibleText } from "@/test/visible-text";

const REVIEWED = "Last review 10/27/2026";
const NOW = "Last review 03/01/2027";
const CHANGED = /policy has changed since its rules were reviewed/i;

function rows() {
  const [base] = copy(coverage);
  return [
    {
      ...base,
      drug_id: "pembrolizumab",
      version: NOW,
      reviewed_by: "maitri",
      reviewed_on: "2026-11-30",
      criteria_status: "active",
      reviewed_version: REVIEWED,
      version_changed: true,
    },
    {
      ...base,
      drug_id: "bevacizumab",
      version: REVIEWED,
      reviewed_by: "maitri",
      reviewed_on: "2026-11-30",
      criteria_status: "active",
      reviewed_version: REVIEWED,
      version_changed: false,
    },
    {
      ...base,
      drug_id: "nivolumab",
      version: "v9",
      criteria_status: null,
      reviewed_version: null,
      version_changed: false,
    },
  ];
}

describe("AC4: the Coverage page marks a policy that changed since its rules were reviewed", () => {
  it("test_ac4_changed_row_is_marked_with_the_reviewed_and_current_versions", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": rows() });
    const row = await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(within(row).getByText(CHANGED)).toBeVisible();
    const text = visibleText(row);
    expect(text).toContain(REVIEWED);
    expect(text).toContain(NOW);
  });

  it("test_ac4_unchanged_row_is_not_marked", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": rows() });
    const row = await screen.findByRole("row", { name: /bevacizumab/ });
    expect(within(row).queryByText(CHANGED)).toBeNull();
    expect(visibleText(row)).not.toMatch(/changed since/i);
  });

  it("test_ac4_edge_row_without_rules_is_not_marked", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": rows() });
    const row = await screen.findByRole("row", { name: /nivolumab/ });
    expect(visibleText(row)).not.toMatch(/changed since/i);
  });

  it("test_ac4_only_the_changed_row_is_marked", async () => {
    renderApp("#/coverage", { "GET /registry/coverage": rows() });
    await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(screen.getAllByText(CHANGED)).toHaveLength(1);
  });

  it("test_ac4_rows_without_the_new_fields_are_not_marked", async () => {
    // An older API response (the recorded fixture) carries no version fields: nothing is marked.
    renderApp("#/coverage", { "GET /registry/coverage": coverage });
    await screen.findByRole("row", { name: /pembrolizumab/ });
    expect(visibleText()).not.toMatch(/changed since/i);
  });
});
