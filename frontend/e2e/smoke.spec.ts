// Task 14: the demo path, end to end, against the running app in recorded-LLM mode (no live
// model calls) on its own e2e database (scripts/e2e_setup.py). No API mocking: every click goes
// through the real UI, API and worker. Assumes `baseURL` points at the UI (see playwright.config).
import { expect, type Locator, type Page, test } from "@playwright/test";

const WORKER_TIMEOUT = 60_000; // PRD §9: about 60 s per case; the worker polls the job queue

test.describe.configure({ timeout: 180_000 });

async function actAsMaitri(page: Page) {
  await page.getByRole("combobox", { name: "Acting as" }).click();
  await page.getByRole("option", { name: /Maitri/ }).click();
}

async function openSimulator(page: Page): Promise<Locator> {
  await page.goto("/#/");
  await actAsMaitri(page);
  await page.getByRole("button", { name: /simulate ehr order/i }).click();
  return page.getByRole("dialog");
}

/** The case id behind a link to a case (Task 24 AC4: the link reads in words, the id is in its address). */
async function linkedCaseId(link: Locator): Promise<string> {
  await expect(link).toBeVisible();
  const href = (await link.getAttribute("href"))!;
  return decodeURIComponent(href.replace(/^#\/cases\//, ""));
}

/** The case id the dialog links to after an order is sent. */
async function sentCaseId(dialog: Locator): Promise<string> {
  return linkedCaseId(dialog.getByRole("link", { name: "Open the case" }));
}

/** Task 24 AC4: the short reference shown for a case ("Ref" + the id without "case-", upper case). */
const caseRef = (caseId: string) => `Ref ${caseId.replace(/^case-/, "").toUpperCase()}`;

async function sendDemoOrder(page: Page, scenario: string): Promise<string> {
  const dialog = await openSimulator(page);
  const name = scenario.replace(/^demo-(\d+)$/, "Demo case $1"); // the card's accessible name (Task 24 AC13)
  await dialog.getByRole("button", { name: `Simulation: send order for ${name}` }).click();
  const caseId = await sentCaseId(dialog);
  await page.keyboard.press("Escape");
  return caseId;
}

/** The queue row for a case, once it shows `label` (the worker settles it asynchronously). */
async function waitInQueue(page: Page, caseId: string, label: string) {
  await page.goto("/#/");
  await expect(async () => {
    await page.reload();
    await expect(page.getByRole("row", { name: `${caseId} ${label}` })).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: WORKER_TIMEOUT });
}

async function openCase(page: Page, caseId: string) {
  await page.goto(`/#/cases/${encodeURIComponent(caseId)}`);
  await expect(page.getByText(caseRef(caseId)).first()).toBeVisible();
}

const approveButton = (page: Page) => page.getByRole("button", { name: /approve and hand off to covermymeds/i });

// ---- AC1: the 4 core demo orders reach their expected status

const CORE: [string, string][] = [
  ["demo-1", "Ready for review"],
  ["demo-2", "Needs documents"],
  ["demo-3", "Criteria not met"],
  ["demo-4", "No PA needed"],
];

for (const [scenario, label] of CORE) {
  test(`AC1: ${scenario} reaches "${label}" in the queue`, async ({ page }) => {
    const caseId = await sendDemoOrder(page, scenario);
    await waitInQueue(page, caseId, label);
  });
}

// ---- AC2: case detail shows citations and the plan-in-program note

test("AC2: a case shows its policy citations, chart evidence and the plan-in-program note", async ({ page }) => {
  const caseId = await sendDemoOrder(page, "demo-1");
  await waitInQueue(page, caseId, "Ready for review");
  await openCase(page, caseId);
  const stage = page.getByRole("listitem", { name: /II\.U\.1-stage Meets the rule/ });
  await expect(stage).toBeVisible();
  // Task 21: the citation and chart evidence sit under "Show proof".
  await stage.getByRole("button", { name: /show proof/i }).click();
  await expect(stage.getByText(/Criteria for Initial Approval, II\.U\.1/)).toBeVisible();
  await expect(stage.getByText(/as of \d{4}-\d{2}-\d{2}/)).toBeVisible();
  await expect(stage.getByRole("list", { name: "Chart evidence" })).toBeVisible();
  await expect(page.getByText("Plan in program")).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: /benefit document/i })).toBeVisible();
});

// ---- AC3: the NCCN gate on a UHC FDA-label stand-in (G14, Mvasi)

test("AC3: approval is blocked until the NCCN box is ticked on a UHC stand-in case", async ({ page }) => {
  const dialog = await openSimulator(page);
  await dialog.getByRole("combobox", { name: "Insurer" }).click(); // Task 30: insurer first
  await page.getByRole("option", { name: "UnitedHealthcare" }).click();
  await dialog.getByRole("combobox", { name: "Patient (synthetic)" }).click();
  await page.getByRole("option", { name: /Test case G14/ }).click(); // Task 24 AC13: named in words
  await dialog.getByRole("combobox", { name: "Regimen" }).click();
  await page.getByRole("option", { name: "FOLFOX + Mvasi" }).click();
  await dialog.getByRole("button", { name: /send custom order/i }).click();
  const caseId = await sentCaseId(dialog);
  await page.keyboard.press("Escape");
  await waitInQueue(page, caseId, "Ready for review");
  await openCase(page, caseId);
  const box = page.getByRole("checkbox", { name: /I confirmed in NCCN that this use is supported/ });
  await expect(box).toBeVisible();
  await expect(approveButton(page)).toBeDisabled();
  await box.click();
  await expect(approveButton(page)).toBeEnabled();
});

// ---- AC4: hand-off and a simulated insurer decision

test("AC4: a ready case is approved, handed off, and the insurer's decision is shown", async ({ page }) => {
  const caseId = await sendDemoOrder(page, "demo-1");
  await waitInQueue(page, caseId, "Ready for review");
  await openCase(page, caseId);
  await expect(approveButton(page)).toBeEnabled();
  await approveButton(page).click();
  await expect(page.getByText(/CoverMyMeds reference/).first()).toBeVisible();
  await expect(page.getByText("Handed off to CoverMyMeds").first()).toBeVisible();
  await page.getByRole("button", { name: /insurer approves/i }).click();
  await expect(page.getByText("Approved by insurer").first()).toBeVisible();
  await waitInQueue(page, caseId, "Approved by insurer");
});

// ---- AC5: drift on the seeded demo-5 approval

test("AC5: a regimen change on the seeded approval shows drift and opens a new case", async ({ page }) => {
  const approved = "case-seed-demo-5";
  await page.goto("/#/");
  await actAsMaitri(page);
  await openCase(page, approved);
  await expect(page.getByText("Approved by insurer").first()).toBeVisible();
  await page.getByRole("button", { name: /simulate regimen change/i }).click();
  const newCaseId = await linkedCaseId(page.getByRole("link", { name: "Open the new case" }));
  expect(newCaseId).not.toBe(approved);
  await expect(async () => {
    await page.reload();
    await expect(page.getByText("Drift: new authorization needed").first()).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: WORKER_TIMEOUT });
  await expect(page.getByText(/will require new authorization/).first()).toBeVisible();
  await page.goto("/#/");
  await expect(page.getByRole("row", { name: new RegExp(newCaseId) })).toBeVisible();
});
