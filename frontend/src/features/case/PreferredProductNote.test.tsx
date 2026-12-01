// Task 27 AC6: a preferred-product order (Mvasi) shows no product rules, and the plain note shows
// with the drug's other notes. The case is the recorded UHC FOLFOX/FOLFIRI + Mvasi response,
// reshaped the way the backend returns it after Task 27: product results gone, one note added.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copy } from "@/test/api-mock";
import afterDrift from "@/test/fixtures/case-after-drift.json";
import { renderApp } from "@/test/render";

const MVASI_NOTE = "Mvasi is the insurer's preferred product, so the preferred-product rules don't apply";
const OTHER_NOTE = "Synthetic other note on this drug";

function caseRoutes(body: { id: string; [key: string]: unknown }) {
  return {
    [`GET /cases/${body.id}`]: body,
    [`GET /cases/${body.id}/outbox`]: [],
    [`GET /cases/${body.id}/audit`]: { transitions: [], steps: [], human_actions: [] },
    [`GET /logs?case_id=${body.id}`]: [],
  };
}

/** The recorded case as Task 27 returns it: no product results on Mvasi, and the note. */
function preferredOrder(notes: string[] = [MVASI_NOTE]) {
  const body = copy(afterDrift);
  const mvasi = body.drugs.find((d) => d.hcpcs === "Q5107")!;
  mvasi.results = mvasi.results.filter((r) => r.kind !== "product");
  (mvasi.notes as string[]) = notes;
  return body;
}

describe("AC6: a preferred-product order on the case screen", () => {
  it("shows no preferred-version rules on the Mvasi drug", async () => {
    const body = preferredOrder();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const region = await screen.findByRole("region", { name: /Mvasi/ });
    expect(within(region).queryByText("preferred-version rule")).not.toBeInTheDocument();
    expect(within(region).queryByText(/Can't take the preferred|intolerance or contraindication/i)).not.toBeInTheDocument();
    // The drug's other rule is still listed.
    expect(within(region).getByRole("listitem", { name: /DSC-crc/ })).toBeVisible();
  });

  it("shows the preferred-product note once on the Mvasi drug", async () => {
    const body = preferredOrder();
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const region = await screen.findByRole("region", { name: /Mvasi/ });
    const notes = within(region).getAllByText(MVASI_NOTE);
    expect(notes).toHaveLength(1);
    expect(notes[0]).toBeVisible();
  });

  it("shows the note with the drug's other notes, on that drug only", async () => {
    const body = preferredOrder([OTHER_NOTE, MVASI_NOTE]);
    renderApp(`#/cases/${body.id}`, caseRoutes(body));
    const region = await screen.findByRole("region", { name: /Mvasi/ });
    expect(within(region).getByText(OTHER_NOTE)).toBeVisible();
    expect(within(region).getByText(MVASI_NOTE)).toBeVisible();
    for (const other of screen.getAllByRole("region").filter((r) => r !== region)) {
      expect(within(other).queryByText(MVASI_NOTE)).not.toBeInTheDocument();
    }
  });
});
