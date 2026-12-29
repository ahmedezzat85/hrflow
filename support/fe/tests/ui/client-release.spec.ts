// Early release from the client page (CON-5a) in a real browser. Made-up data only.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const AGREEMENT = "00000000-0000-4000-8000-000000000401";
const PRODUCT = "Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";
const client = {
  id: ID, name: "Example Hospital", name_ar: null, legal_name: null, tax_number: null, address: null, city: null,
  phone: null, note: null, archived_at: null, archived_by: null, added_at: "2027-01-01T08:00:00Z", added_by: null,
  version: 1, contacts: [],
  sites: [{ id: "s1", name: "Main site", city: null, address: null, time_zone: "Africa/Cairo", note: null, version: 1 }],
  products: [{ id: "l1", site_id: "s1", product_id: "p1", product_name: PRODUCT, product_archived: false,
    bought: "direct", distributor: null, installed_on: null, version: 1 }],
};
const waits = { day: "2027-01-05", billed_to: [], lines: [{ line_id: "l1", result: "not_covered",
  reason_code: "waits_release", kind: "annual", agreement_number: "AGR-2027-0001", covered_until: null, starts_on: null,
  ended_on: null, refused_on: null }],
  contracts: [{ id: AGREEMENT, number: "AGR-2027-0001", start_date: "2027-01-01", end_date: "2027-12-31",
    status: "agreed", sites: ["Main site"], never_released_on: null }] };
const released = { ...waits, lines: [{ ...waits.lines[0], result: "covered", reason_code: "active",
  covered_until: "2027-12-31" }] };
const CONTRACT = { id: AGREEMENT, number: "AGR-2027-0001", version: 2, status: "agreed", client_id: ID,
  client_name: client.name, lines: [{ site_id: "site-1", site_name: "Main site" }] };
const STATE = { version: 2, started_before: false, request: null as object | null, kept: null,
  waiting: [{ site_name: "Main site", product_name: PRODUCT, starts_on: "2027-01-05", end_date: "2027-12-31",
    asked: false }] };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page, manager: boolean, app = "contracts") {
  const session = sessionFor("officer");
  const permissions = manager ? [...new Set([...session.permissions, "contracts.cover.release"])]
    : session.permissions.filter((p) => p !== "contracts.cover.release");
  const server = { cover: waits as object, state: STATE, sent: [] as [string, unknown][], failPage: false };
  await page.route("**/api/session", (r) => json(r, { ...session, permissions }));
  await page.route("**/api/products", (r) => json(r, { products: [] }));
  await page.route(`**/api/clients/${ID}**`, (r) => r.request().url().endsWith("/opened")
    ? r.fulfill({ status: 204 }) : json(r, client));
  await answerCover(page, () => server.cover);
  await page.route("**/api/grace**", (r) => json(r, { longest_days: 14, covers: [] }));
  await page.route("**/api/agreements/*/page", (r) => json(r, CONTRACT, server.failPage ? 500 : 200));
  await page.route("**/api/agreements/*/release**", (r) => {
    if (r.request().method() === "GET") return json(r, server.state);
    const path = new URL(r.request().url()).pathname.split(`${AGREEMENT}/`)[1]!;
    server.sent.push([path, r.request().postDataJSON()]);
    if (path === "release") {
      server.cover = released;
      server.state = { ...STATE, version: 3, started_before: true, waiting: [] };
    } else {
      server.state = { ...STATE, request: { id: "request-1", reason: "They go live.", by: "Omar Example",
        at: "2027-01-05T08:00:00Z", out_of_date: false } };
    }
    return json(r, {});
  });
  return { server, go: async () => {
    await page.goto(`/${app}/clients/${ID}`);
    await expect(page.getByTestId("client-page")).toBeVisible();
  } };
}

const row = (page: Page) => page.getByTestId("client-products").locator("tbody tr").first();
const form = (page: Page) => page.getByTestId("release-form");

test("a manager releases from the product's row, and what was done stays said", async ({ page }) => {
  const { server, go } = await open(page, true);
  await go();
  await row(page).getByRole("button", { name: "Release cover early" }).click();
  await expect(form(page)).toContainText("The whole contract");
  await expect(form(page)).toContainText(`Main site · ${PRODUCT}: from 5 January 2027`);
  await form(page).getByRole("textbox").fill("Payment promised");
  await page.getByRole("button", { name: "Release cover", exact: true }).click();
  await expect(form(page)).toBeHidden();
  expect(server.sent).toEqual([["release", { version: 2, reason: "Payment promised", request_id: null }]]);
  await expect(page.getByRole("status").filter({ hasText: "Released" })).toContainText("AGR-2027-0001");
  await expect(row(page).getByRole("button", { name: "Release cover early" })).toHaveCount(0);
  await expect(row(page)).toContainText("Covered");
});

test("an officer asks from the row; then the request is said and nobody asks again", async ({ page }) => {
  const { server, go } = await open(page, false);
  await go();
  await row(page).getByRole("button", { name: "Ask for early release" }).click();
  await form(page).getByRole("textbox").fill("They go live.");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByTestId("release-asked")).toContainText("Omar Example asks for early release");
  await expect(page.getByTestId("release-asked")).toContainText("AGR-2027-0001");
  await expect(row(page).getByRole("button", { name: /release/i })).toHaveCount(0);
  expect(server.sent).toEqual([["release/ask", { version: 2, reason: "They go live." }]]);
});

test("a request is answered from its contract's band only, which names the lines asked for", async ({ page }) => {
  const { server, go } = await open(page, true);
  // The officer asked for one line; another was added at the same site since.
  server.state = { ...STATE, request: { id: "request-1", reason: "They go live.", by: "Omar Example",
    at: "2027-01-05T08:00:00Z", out_of_date: false },
    waiting: [{ ...STATE.waiting[0]!, asked: true }, { ...STATE.waiting[0]!, product_name: "Added later", asked: false }] };
  await go();
  await expect(page.getByTestId("release-asked")).toBeVisible();
  await expect(row(page).getByRole("button", { name: /answer|release/i })).toHaveCount(0);
  await page.getByTestId("release-asked").getByRole("button", { name: "Answer" }).click();
  await expect(form(page).getByRole("listitem")).toHaveText([`Main site · ${PRODUCT}: from 5 January 2027`]);
  await expect(form(page)).not.toContainText("Added later");
});

test("a contract that cannot be read offers nothing and can be tried again", async ({ page }) => {
  const { server, go } = await open(page, true);
  server.failPage = true;
  await go();
  await expect(page.getByText("What waits for release could not be read.")).toBeVisible();
  await expect(row(page).getByRole("button", { name: "Release cover early" })).toHaveCount(0);
  server.failPage = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(row(page).getByRole("button", { name: "Release cover early" })).toBeVisible();
});

test("the Support Desk's client page offers no release", async ({ page }) => {
  const { go } = await open(page, true, "desk");
  await go();
  await expect(row(page)).toContainText("waits for release");
  await expect(row(page).getByRole("button", { name: /release/i })).toHaveCount(0);
});

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`readable, ${theme}, ${width}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 844 });
      const { go } = await open(page, false);
      await go();
      const shot = async (name: string) => {
        expect(await unreadable(page)).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/rel-${name}-${theme}-${width}.png` });
      };
      await row(page).getByRole("button", { name: "Ask for early release" }).click();
      await shot("form");
      await form(page).getByRole("textbox").fill("They go live.");
      await page.getByRole("button", { name: "Send request" }).click();
      await expect(page.getByTestId("release-asked")).toBeVisible();
      await shot("sent");
    });
  }
}
