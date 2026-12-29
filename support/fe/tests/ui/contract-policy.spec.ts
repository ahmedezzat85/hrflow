// Choosing a contract's SLA policy (CON-7) in a real browser, with made-up answers. Who may choose, and what is
// refused, are the backend's (be/tests/test_contracts_sla.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

type Choice = components["schemas"]["ContractPolicy"];
type Policy = components["schemas"]["Policy"];

const ID = "00000000-0000-4000-8000-000000000201";
const target = (first_reply_minutes: number, solution_minutes: number) => ({ first_reply_minutes, solution_minutes });
const standard: Policy = { id: "p1", name: "Standard", version: 1, is_default: true, confirmed: null, used_by: 0,
  targets: { critical: target(60, 480), high: target(240, 960), normal: target(480, 2400) } };
const priority: Policy = { ...standard, id: "p2", name: "Priority", is_default: false, version: 3,
  targets: { ...standard.targets, critical: target(30, 240) } };
const now: Choice = { version: 2, policy_id: "p1", name: "Standard", archived: false, choices: [standard, priority] };
const contract = {
  id: ID, number: "AGR-2026-0311", version: 2, status: "agreed", client_id: "client-1", client_name: "مركز المثال",
  billed_to_id: null, billed_to_name: null, owner_id: null, owner_name: null, follow_up_on: null, currency: "EGP",
  pricing: "total", total: null, start_date: null, end_date: null,
  cover: { state: "waiting", note: "waits_release", on: null, days: null }, sla_policy_name: "Standard",
  closed_reason: null, closed_by_name: null, closed_on: null, lines: [], history: [],
};

async function open(page: Page, answers: { status?: number; json: unknown }[] = [], reads: Choice[] = [now],
                    role: RoleName = "manager") {
  const sent: unknown[] = [];
  let read = 0;
  let name = "Standard";
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor(role) }));
  await page.route("**/api/agreements/*/page", (route) => route.fulfill({ json: { ...contract, sla_policy_name: name } }));
  await page.route("**/api/agreements/*/files", (route) => route.fulfill({ json: { files: [] } }));
  await page.route("**/api/agreements/*/sla", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: reads[Math.min(read++, reads.length - 1)] });
    sent.push(route.request().postDataJSON());
    const answer = answers.shift() ?? { json: { ...now, version: 3, policy_id: "p2", name: "Priority" } };
    if (!answer.status) name = "Priority";
    return route.fulfill({ status: answer.status ?? 200, json: answer.json });
  });
  await page.goto(`/contracts/contracts/${ID}`);
  await expect(page.getByTestId("contract-page")).toContainText("Standard");
  return sent;
}

const change = (page: Page) => page.getByRole("button", { name: "Change the SLA policy" });
const window_ = (page: Page) => page.getByRole("dialog");
const save = (page: Page) => window_(page).getByRole("button", { name: "Save", exact: true });

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the window lists the policies, can be read and fits (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await change(page).click();
      await expect(window_(page).getByRole("radio", { name: /Standard/ })).toBeChecked();
      await expect(window_(page)).toContainText("Critical: reply 30 min, solution 4 h");
      await expect(window_(page)).toContainText("Open tickets keep theirs.");
      await expect(save(page)).toBeDisabled(); // nothing chosen yet that differs
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    });
  }
}

test("choosing needs a reason, sends what was read and shows the new policy", async ({ page }) => {
  const sent = await open(page);
  await change(page).click();
  await window_(page).getByRole("radio", { name: /Priority/ }).check();
  await save(page).click();
  await expect(window_(page).getByRole("alert")).toContainText("Write the reason.");
  expect(sent).toEqual([]);
  await window_(page).getByLabel("Reason").fill("The client asked");
  await save(page).click();
  await expect(window_(page)).toBeHidden();
  await expect(page.getByText("This contract now uses Priority.")).toBeVisible();
  expect(sent).toEqual([{ version: 2, policy_id: "p2", policy_version: 3, reason: "The client asked" }]);
});

test("changed meanwhile: it is read again, and the next save uses the new versions", async ({ page }) => {
  const newer: Choice = { ...now, version: 4, choices: [standard, { ...priority, version: 5 }] };
  const sent = await open(page, [{ status: 409, json: { detail: "changed" } }], [now, newer]);
  await change(page).click();
  await window_(page).getByRole("radio", { name: /Priority/ }).check();
  await window_(page).getByLabel("Reason").fill("The client asked");
  await save(page).click();
  await expect(window_(page).getByRole("alert")).toContainText("Check it and save again.");
  await save(page).click();
  await expect(window_(page)).toBeHidden();
  expect(sent[1]).toEqual({ version: 4, policy_id: "p2", policy_version: 5, reason: "The client asked" });
});

test("without the right to manage SLA there is no change button", async ({ page }) => {
  await open(page, [], [now], "officer");
  await expect(change(page)).toHaveCount(0);
});

test("a price changed by someone else is never agreed from the old page after choosing a policy", async ({ page }) => {
  await open(page);
  const priced = { ...contract, status: "proposed", total: "90000.00" };
  let answer: "old" | "fails" | "new" = "old";
  await page.route("**/api/agreements/*/page", (route) => answer === "fails" ? route.fulfill({ status: 500, json: {} })
    : route.fulfill({ json: answer === "old" ? priced
      : { ...priced, total: "120000.00", version: 4, sla_policy_name: "Priority" } }));
  await page.reload();
  const agree = page.getByRole("button", { name: "Mark as agreed" });
  await expect(agree).toBeVisible();
  await change(page).click();
  await window_(page).getByRole("radio", { name: /Priority/ }).check();
  await window_(page).getByLabel("Reason").fill("The client asked");
  answer = "fails";
  await save(page).click();
  const again = page.getByRole("button", { name: "Try again" });
  await expect(again).toBeVisible();
  await expect(agree).toHaveCount(0);
  answer = "new";
  await again.click();
  await expect(page.getByTestId("contract-page")).toContainText("120,000");
  await expect(agree).toBeVisible();
});
