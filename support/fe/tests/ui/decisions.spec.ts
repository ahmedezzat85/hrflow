// The Manager decisions page (CON-5a) in a real browser. Made-up data only.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const NAME = "A Very Long Made-up Name Of A Radiology Center That Does Not Fit On A Phone, East Branch";
const LONG = "Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";
const line = (n: number, extra: object = {}) =>
  ({ site_name: "Main site", product_name: `${LONG} ${n}`, end_date: "2027-01-20", no_days: false, ...extra });
const row = (id: string, decision: string, extra: object = {}) => ({
  id, at: "2026-12-27T10:00:00Z", day: "2026-12-27", decision, client_id: "client-1", client_name: NAME,
  agreement_id: "agreement-1", agreement_number: "AGR-2026-0311", lines: [line(1)],
  reason: "Signed contract received, payment promised", by: "Hany Example", ...extra,
});
const ROWS = [
  row("1", "release", { lines: [1, 2, 3, 4].map((n) => line(n)) }),
  row("2", "grace", { lines: [line(1), line(2, { end_date: null, no_days: true })] }),
  row("3", "free", { agreement_id: null, agreement_number: null, lines: [line(5, { end_date: null })], by: null }),
];

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page) {
  const session = sessionFor("officer");
  const server = { asked: [] as (string | null)[], failing: false };
  await page.route("**/api/session", (r) => json(r, { ...session,
    permissions: [...new Set([...session.permissions, "contracts.cover.release"])] }));
  await page.route("**/api/manager-decisions**", (r) => {
    const wanted = new URL(r.request().url()).searchParams.get("month");
    server.asked.push(wanted);
    const month = wanted ?? "2026-12";
    return json(r, { month, this_month: "2026-12", rows: month === "2026-12" ? ROWS : [] },
      server.failing ? 500 : 200);
  });
  await page.goto("/contracts/decisions");
  return server;
}

const rows = (page: Page) => page.getByRole("table", { name: "Manager decisions" }).locator("tbody tr");
const filter = (page: Page, name: string) => page.getByRole("group", { name: "Show decisions" })
  .getByRole("button", { name: new RegExp(`^${name} \\d+$`) });

test("a month's decisions, each line with its own date, filtered by kind", async ({ page }) => {
  await open(page);
  await expect(rows(page)).toHaveCount(3);
  await expect(filter(page, "All")).toHaveText("All 3");
  await expect(rows(page).nth(0)).toContainText("27 Dec");
  await expect(rows(page).nth(0).locator("summary")).toHaveText("4 lines");
  await rows(page).nth(0).locator("summary").click();
  await expect(rows(page).nth(0)).toContainText(`Main site · ${LONG} 4, until 20 January 2027`);
  await expect(rows(page).nth(1)).toContainText(`${LONG} 2: no days, other cover replaced it`);
  await expect(rows(page).nth(2)).toContainText(`${LONG} 5, no end date`);
  await expect(rows(page).nth(2)).toContainText("Name not known");
  await filter(page, "Grace").click();
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page)).toContainText("AGR-2026-0311");
});

test("another month is read; an empty one leads back", async ({ page }) => {
  const server = await open(page);
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page.getByTestId("decisions-empty")).toContainText("No decisions in November 2026");
  await expect(page.getByLabel("Month")).toHaveValue("2026-11");
  await page.getByRole("button", { name: "Back to December 2026" }).click();
  await expect(rows(page)).toHaveCount(3);
  await page.getByLabel("Month").selectOption("2025-12");
  await expect(page.getByTestId("decisions-empty")).toContainText("December 2025");
  expect(server.asked).toEqual([null, "2026-11", "2026-12", "2025-12"]);
});

test("a month that cannot be read shows no other month's decisions, and can be tried again", async ({ page }) => {
  const server = await open(page);
  await expect(rows(page)).toHaveCount(3);
  server.failing = true;
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(rows(page)).toHaveCount(0);
  server.failing = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("decisions-empty")).toContainText("November 2026");
});

for (const theme of THEMES) {
  for (const width of [1280, 390]) {
    test(`readable, ${theme}, ${width} wide`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await useTheme(page, theme);
      await open(page);
      await expect(rows(page)).toHaveCount(3);
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
      if (process.env.SHOTS) {
        await page.screenshot({ path: `${process.env.SHOTS}/dec-${theme}-${width}.png`, fullPage: true });
      }
    });
  }
}
