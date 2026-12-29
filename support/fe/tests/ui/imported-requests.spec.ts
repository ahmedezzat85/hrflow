// Answering what an import left waiting (CON-9b) in a real browser, with made-up answers. What accept and refuse do is
// the backend's (be/tests/test_contracts_answering.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

type Request = components["schemas"]["Waiting"];

const grace: Request = {
  id: "r1", version: 1, kind: "grace", client_id: "c1", client_name: "مستشفى المثال", agreement_id: "a1",
  number: "AGR-2026-0001", reason: "Promised by the previous team", by: "Omar Example", at: "2026-12-20T09:00:00Z",
  out_of_date: false, seen: "a".repeat(64),
  lines: [{ site_name: "Main site", product_name: "Example Archive", start_date: "2027-01-01", end_date: "2027-01-31",
    no_days: false, term: { start_date: "2026-01-01", end_date: "2026-12-31", if_refused: "cancelled" } }],
};

async function open(page: Page, answers: { status?: number; json: unknown }[] = [], reads: Request[][] = [[grace]]) {
  const sent: { path: string; body: unknown }[] = [];
  let read = 0;
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor("manager") }));
  await page.route("**/api/contracts/waiting", (route) => route.fulfill({ json: { rows: [] } }));
  await page.route(/\/api\/requests(\/.*)?$/, (route) => {
    const request = route.request();
    if (request.method() === "GET") return route.fulfill({ json: { requests: reads[Math.min(read++, reads.length - 1)] } });
    sent.push({ path: new URL(request.url()).pathname, body: request.postDataJSON() });
    const answer = answers.shift() ?? { json: { requests: [] } };
    return route.fulfill({ status: answer.status ?? 200, json: answer.json });
  });
  await page.goto("/contracts/waiting");
  await page.getByTestId("account-button").waitFor();
  return sent;
}

const window_ = (page: Page) => page.getByRole("dialog");
const press = (page: Page, name: string) => window_(page).getByRole("button", { name, exact: true }).click();
const answerButton = (page: Page) => page.getByRole("button", { name: /^Answer for/ });

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the list and the window say what is asked, and fit (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await expect(page.getByRole("region", { name: "Imported cover to answer" })).toContainText("Grace period");
      await expect(page.getByText("Nothing is waiting")).toHaveCount(0);
      expect(await unreadable(page)).toEqual([]);
      await answerButton(page).click();
      await expect(window_(page)).toContainText("Cover from 1 January 2027 to 31 January 2027");
      await expect(window_(page)).toContainText("refusing cancels it");
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    });
  }
}

test("an answer needs a reason and sends what was seen", async ({ page }) => {
  const sent = await open(page);
  await answerButton(page).click();
  await press(page, "Accept");
  await expect(window_(page).getByRole("alert")).toContainText("Write the reason.");
  expect(sent).toEqual([]);
  await window_(page).getByLabel("Reason for your answer").fill("Agreed with the client");
  await press(page, "Accept");
  await expect(window_(page)).toBeHidden();
  await expect(page.getByText("Accepted for مستشفى المثال")).toBeVisible();
  await expect(page.getByText("Nothing is waiting")).toBeVisible();
  expect(sent).toEqual([{ path: "/api/requests/r1/accept",
    body: { version: 1, seen: "a".repeat(64), reason: "Agreed with the client" } }]);
});

test("changed meanwhile: it is shown again and the next answer uses what is now shown", async ({ page }) => {
  const now: Request = { ...grace, version: 2, seen: "b".repeat(64), out_of_date: true };
  const sent = await open(page, [{ status: 409, json: { detail: "the request has changed since it was listed" } }],
    [[grace], [now]]);
  await answerButton(page).click();
  await window_(page).getByLabel("Reason for your answer").fill("Too late");
  await press(page, "Accept");
  await expect(window_(page).getByRole("alert")).toContainText("Check it again");
  await expect(window_(page)).toContainText("it can only be refused");
  await expect(window_(page).getByRole("button", { name: "Accept" })).toBeDisabled();
  await press(page, "Refuse");
  await expect(window_(page)).toBeHidden();
  expect(sent[1]).toEqual({ path: "/api/requests/r1/refuse",
    body: { version: 2, seen: "b".repeat(64), reason: "Too late" } });
});

test("answered by someone else: nothing is left to press", async ({ page }) => {
  await open(page, [{ status: 409, json: { detail: "changed" } }], [[grace], []]);
  await answerButton(page).click();
  await window_(page).getByLabel("Reason for your answer").fill("Yes");
  await press(page, "Accept");
  await expect(window_(page).getByRole("alert")).toContainText("Someone else has answered it");
  await expect(window_(page).getByRole("button", { name: "Refuse" })).toBeDisabled();
});

test("the window cannot be closed while the answer is being saved", async ({ page }) => {
  await open(page);
  let release = () => {};
  const held = new Promise<void>((done) => { release = done; });
  await page.route("**/api/requests/r1/accept", async (route) => {
    await held;
    await route.fulfill({ json: { requests: [] } });
  });
  await answerButton(page).click();
  await window_(page).getByLabel("Reason for your answer").fill("Yes");
  await press(page, "Accept");
  await expect(window_(page).getByRole("button", { name: "Cancel" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await expect(window_(page)).toBeVisible();
  release();
  await expect(window_(page)).toBeHidden();
});
