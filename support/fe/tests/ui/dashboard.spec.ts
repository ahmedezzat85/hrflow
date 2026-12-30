// The Contracts start page (CON-8) in a real browser. The API is answered here with made-up data; which lines there
// are is the backend's (be/tests/test_contracts_dashboard.py).
import { expect, test, type Page } from "@playwright/test";

import type { components } from "../../src/api/schema";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type SessionReply } from "./roles";

type Item = components["schemas"]["AttentionItem"];

const item = (kind: string, more: Partial<Item> = {}): Item => ({
  kind: kind as Item["kind"], client_id: "c1", client_name: "Example Hospital", agreement_id: "a1",
  number: "AGR-2026-0001", on: "2026-12-27", days: null, by: null, sites: ["Main site"], lines: 1,
  note: null, amount: null, currency: null, alert_id: null, version: null, ...more,
});
const busy: components["schemas"]["Dashboard"] = {
  today: "2026-12-27", covered: 4, not_covered: 2, ending: 1, unpaid: null,
  attention: [
    item("release_asked", { by: "Mona Example", sites: ["East", "Main site", "West"], lines: 3 }),
    item("cloud_to_confirm", { agreement_id: null, number: null, on: "2026-12-22", days: 3,
      client_name: "مستشفى المثال" }),
    item("cloud_to_confirm", { agreement_id: null, number: null, on: "2026-12-28", days: 0 }),
    item("import_asked", { by: "Mona Example" }),
    item("follow_up"),
    item("ending", { days: 19, lines: 2, on: "2027-01-15" }),
    item("released_unpaid", { on: "2026-03-29",
      client_name: "Example Specialised Radiology and Diagnostic Imaging Centre for Women and Children" }),
  ],
};
const quiet = { ...busy, not_covered: 0, ending: 0, attention: [] };
const listRow: components["schemas"]["ListRow"] = {
  id: "a1", number: "AGR-2026-0001", status: "active", client_id: "c1", client_name: "Example Hospital",
  sites: ["Main site"], products: ["Example Archive"], cover: { state: "ending", note: "ends_in", days: 19, on: "2027-01-15" },
  end_date: "2027-01-15", total: "150000.00", currency: "EGP", money: null,
};

async function open(page: Page, body: unknown = busy, person: SessionReply = sessionFor("manager"), path = "/contracts/") {
  await page.route("**/api/session", (route) => route.fulfill({ json: person }));
  await page.route("**/api/dashboard", (route) => route.fulfill({ json: body }));
  await page.route("**/api/dashboard/contracts?*", (route) =>
    route.fulfill({ json: route.request().url().includes("show=ending")
      ? { total: 1, rows: [listRow] } : { total: 0, rows: [] } }));
  await page.goto(path);
  await page.getByTestId("account-button").waitFor();
}

const lines = (page: Page) => page.getByRole("region", { name: /Needs attention/ }).getByRole("listitem");

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the numbers, what needs attention, and a number's list (${theme}, ${width} wide)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await useTheme(page, theme);
      await open(page);
      await expect(page.getByText("Sunday 27 December 2026")).toBeVisible();
      await expect(page.getByRole("button", { name: "New contract" })).toBeVisible();
      await expect(page.getByTestId("number-covered")).toContainText("4");
      await expect(page.getByTestId("number-ending")).toContainText("ends within 30 days");
      await expect(lines(page)).toHaveCount(7);
      await expect(lines(page).nth(0)).toContainText("Early release asked");
      await expect(lines(page).nth(0)).toContainText("3 sites");
      await expect(lines(page).nth(0)).toContainText("Mona Example, today");
      await expect(lines(page).nth(1)).toContainText("Cloud cover to confirm");
      await expect(lines(page).nth(1)).toContainText("3 working days late");
      await expect(lines(page).nth(1).getByRole("link")).toHaveAttribute("href", "/contracts/waiting");
      await expect(lines(page).nth(2)).toContainText("answer by 28 December 2026");
      await expect(lines(page).nth(3)).toContainText("Imported cover to answer");
      await expect(lines(page).nth(3).getByRole("link")).toHaveAttribute("href", "/contracts/waiting");
      await expect(lines(page).nth(4)).toContainText("deal");
      await expect(lines(page).nth(5)).toContainText("A cover line ends in 19 days");
      await expect(lines(page).nth(5).getByRole("link", { name: /^Renew/ }))
        .toHaveAttribute("href", "/contracts/contracts/a1");
      await expect(lines(page).nth(6)).toContainText("released 29 March 2026");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);

      await page.getByTestId("number-ending").click();
      await expect(page.getByRole("heading", { name: "Ending within 30 days" })).toBeVisible();
      await expect(page.getByText("1 contract", { exact: true })).toBeVisible();
      await expect(page.getByRole("link", { name: "Example Hospital" })).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await unlike(page)).toEqual([]);
      await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link").click();
      await expect(page.getByTestId("number-ending")).toBeVisible();
    });
  }
}

test("a quiet day and an empty list", async ({ page }) => {
  await open(page, quiet);
  await expect(page.getByText("Nothing needs you today")).toBeVisible();
  await page.getByTestId("number-not_covered").click();
  await expect(page.getByText("Nothing in this list today")).toBeVisible();
});

test("who may not add clients is offered no new client", async ({ page }) => {
  await open(page, quiet, sessionFor("viewer"));
  await expect(page.getByTestId("number-covered")).toBeVisible();
  await expect(page.getByRole("button", { name: "New client" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New contract" })).toHaveCount(0);
});

test("a failed read says so and can be tried again", async ({ page }) => {
  let reads = 0;
  await page.route("**/api/session", (route) => route.fulfill({ json: sessionFor("manager") }));
  await page.route("**/api/dashboard", (route) =>
    ++reads === 1 ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ json: quiet }));
  await page.goto("/contracts/");
  await page.getByRole("button", { name: /try again/i }).click();
  await expect(page.getByText("Nothing needs you today")).toBeVisible();
});
