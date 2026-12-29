// Early release on a contract's page (CON-5a) in a real browser, with a made-up contract.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000401";
const cover = { state: "waiting", note: "waits_release", on: null, days: null };
const line = (n: number) => ({
  id: `line-${n}`, site_id: "site-1", site_name: "Main branch", product_id: `product-${n}`,
  product_name: `Example product ${n}`, start_date: "2027-01-01", end_date: "2027-12-31", amount: null, cover,
});
const CONTRACT = {
  id: ID, number: "AGR-2026-0311", version: 2, status: "agreed", client_id: "client-1",
  client_name: "A Very Long Made-up Name Of A Radiology Center That Does Not Fit On A Phone, East Branch",
  billed_to_id: null, billed_to_name: null, owner_id: "staff-1", owner_name: "Dina Example", follow_up_on: null,
  currency: "EGP", pricing: "total", total: "54000.00", start_date: "2027-01-01", end_date: "2027-12-31", cover,
  sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null, lines: [line(1), line(2)],
  history: [{ on: "2026-12-27", kind: "agreed", by: "Dina Example" }],
};
const waiting = (n: number, asked = false) => ({ site_name: "Main branch", product_name: `Example product ${n}`,
  starts_on: "2027-01-05", end_date: "2027-12-31", asked });
const STATE = { version: 2, started_before: false, waiting: [waiting(1), waiting(2)], request: null as object | null,
  kept: null as object | null };
const request = (extra = {}) => ({ id: "request-1", reason: "The radiologists start on 1 January.", by: "Omar Example",
  at: "2027-01-04T08:54:00Z", out_of_date: false, ...extra });

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** `server` is what the API says now; a test changes it as the server would. */
async function answer(page: Page, role: "officer" | "owner", state: object = STATE) {
  const session = sessionFor("officer");
  const permissions = role === "owner" ? [...new Set([...session.permissions, "contracts.cover.release"])]
    : session.permissions.filter((p) => p !== "contracts.cover.release");
  const server = { state: state as typeof STATE, contract: CONTRACT as object,
    sent: [] as { path: string; body: Record<string, unknown> }[],
    reply: { status: 200, body: {} as object }, after: null as (() => void) | null };
  await page.route("**/api/session", (r) => json(r, { ...session, permissions }));
  await page.route("**/api/agreements/*/page", (r) => json(r, server.contract));
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/release**", (r) => {
    if (r.request().method() === "GET") return json(r, server.state);
    server.sent.push({ path: new URL(r.request().url()).pathname.split(`${ID}/`)[1]!,
      body: r.request().postDataJSON() as Record<string, unknown> });
    server.after?.();
    return json(r, server.reply.body, server.reply.status);
  });
  await page.goto(`/contracts/contracts/${ID}`);
  return server;
}

const main = (page: Page) => page.getByTestId("contract-page");
const form = (page: Page) => page.getByTestId("release-form");
const why = (page: Page) => form(page).getByRole("textbox");

test("a manager releases the whole contract, and must say why", async ({ page }) => {
  const server = await answer(page, "owner");
  await page.getByRole("button", { name: "Release cover early" }).click();
  for (const words of ["The whole contract", "2 · Main branch", "5 January 2027"]) {
    await expect(form(page)).toContainText(words);
  }
  await why(page).fill("   ");
  await page.getByRole("button", { name: "Release cover", exact: true }).click();
  await expect(page.getByText("Write the reason.")).toBeVisible();
  expect(server.sent).toEqual([]);
  server.after = () => (server.state = { ...STATE, version: 3, started_before: true, waiting: [] });
  await why(page).fill(" Payment promised ");
  await page.getByRole("button", { name: "Release cover", exact: true }).click();
  await expect(form(page)).toBeHidden();
  expect(server.sent).toEqual([{ path: "release", body: { version: 2, reason: "Payment promised", request_id: null } }]);
  await expect(main(page)).toContainText("Cover starts: 5 January 2027. Payment is still expected.");
  await expect(page.getByRole("button", { name: "Release cover early" })).toHaveCount(0);
});

test("an officer asks, then sees the request and no second button", async ({ page }) => {
  const server = await answer(page, "officer");
  await page.getByRole("button", { name: "Ask for early release" }).click();
  server.after = () => (server.state = { ...STATE, request: request() });
  await why(page).fill("The radiologists start on 1 January.");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByTestId("release-asked")).toContainText("Omar Example asks for early release");
  await expect(page.getByTestId("release-asked")).toContainText("A manager answers.");
  expect(server.sent[0]!.path).toBe("release/ask");
  await expect(main(page).getByRole("button", { name: /release|Answer/ })).toHaveCount(0);
});

test("a manager answers: release what was asked, or keep waiting", async ({ page }) => {
  const asked = { ...STATE, waiting: [waiting(1, true), waiting(2)], request: request() };
  const server = await answer(page, "owner", asked);
  await page.getByRole("button", { name: "Answer" }).click();
  await expect(form(page)).toContainText("The radiologists start on 1 January.");
  await expect(form(page)).toContainText("1 line");
  await why(page).fill("Signed contract received");
  await page.getByRole("button", { name: "Release", exact: true }).click();
  await expect(form(page)).toBeHidden();
  expect(server.sent[0]).toEqual({ path: "release",
    body: { version: 2, reason: "Signed contract received", request_id: "request-1" } });

  await page.getByRole("button", { name: "Answer" }).click();
  server.after = () => (server.state = { ...STATE,
    kept: { reason: "Wait for the first transfer.", by: "Hany Example", at: "2027-01-05T09:00:00Z" } });
  await why(page).fill("Wait for the first transfer.");
  await page.getByRole("button", { name: "Keep waiting" }).click();
  await expect(page.getByTestId("release-kept")).toContainText("Hany Example, 5 January 2027");
  expect(server.sent[1]!.path).toBe("release/keep-waiting");
  await expect(main(page)).not.toContainText("Payment is still expected");
});

test("an out of date request is not accepted: releasing sends no request", async ({ page }) => {
  const server = await answer(page, "owner", { ...STATE, request: request({ out_of_date: true }) });
  await page.getByRole("button", { name: "Answer" }).click();
  await expect(form(page)).toContainText("has changed since");
  await expect(form(page)).toContainText("The whole contract");
  await why(page).fill("Payment promised");
  await page.getByRole("button", { name: "Release", exact: true }).click();
  await expect.poll(() => server.sent[0]?.body.request_id).toBeNull();
});

test("lines added later have their own band", async ({ page }) => {
  await answer(page, "owner", { ...STATE, started_before: true, waiting: [waiting(2)] });
  await expect(page.getByTestId("release-added")).toContainText("1 line added later is not covered yet");
  await expect(page.getByRole("button", { name: "Release cover early" })).toHaveCount(0);
  await page.getByRole("button", { name: "Release the added lines" }).click();
  await expect(form(page)).toContainText("1 line");
  await expect(form(page)).not.toContainText("The whole contract");
});

test("lines that start on different days each say their own day, before and after", async ({ page }) => {
  const two = [{ ...waiting(1), starts_on: "2027-03-26" }, { ...waiting(2), starts_on: "2027-04-05" }];
  const server = await answer(page, "owner", { ...STATE, waiting: two });
  await page.getByRole("button", { name: "Release cover early" }).click();
  const each = ["Main branch · Example product 1: from 26 March 2027", "Main branch · Example product 2: from 5 April 2027"];
  for (const words of ["Each line has its own day", ...each]) await expect(form(page)).toContainText(words);
  server.after = () => (server.state = { ...STATE, version: 3, started_before: true, waiting: [] });
  await why(page).fill("Payment promised");
  await page.getByRole("button", { name: "Release cover", exact: true }).click();
  for (const words of ["Each line is covered from its own day.", ...each]) await expect(main(page)).toContainText(words);
  await expect(main(page)).not.toContainText("Cover starts:");
});

test("asking for added lines speaks only of those asked for", async ({ page }) => {
  await answer(page, "officer", { ...STATE, started_before: true, waiting: [waiting(2)] });
  await page.getByRole("button", { name: "Ask for early release" }).click();
  await expect(form(page)).toContainText("The lines asked for are not covered until then.");
  await expect(form(page)).not.toContainText("Nothing is covered");
});

test("a contract changed meanwhile stops the window", async ({ page }) => {
  const server = await answer(page, "owner");
  await page.getByRole("button", { name: "Release cover early" }).click();
  server.reply = { status: 409, body: { detail: "changed by someone else" } };
  server.after = () => {
    server.contract = { ...CONTRACT, version: 3 };
    server.state = { ...STATE, version: 3 };
  };
  await why(page).fill("Payment promised");
  await page.getByRole("button", { name: "Release cover", exact: true }).click();
  await expect(form(page)).toContainText("The contract changed while this window was open.");
  await expect(page.getByRole("button", { name: "Release cover", exact: true })).toBeDisabled();
  expect(server.sent).toHaveLength(1);
});

test("what waits cannot be read: said, with Try again; a proposed deal asks nothing", async ({ page }) => {
  const server = await answer(page, "owner");
  await page.unroute("**/api/agreements/*/release**");
  await page.route("**/api/agreements/*/release", (r) => json(r, {}, 500));
  await page.reload();
  await expect(page.getByTestId("release-unread")).toContainText("could not be read");
  await page.unroute("**/api/agreements/*/release");
  await page.route("**/api/agreements/*/release", (r) => json(r, STATE));
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("button", { name: "Release cover early" })).toBeVisible();
  server.contract = { ...CONTRACT, status: "proposed" };
  let reads = 0;
  page.on("request", (r) => (reads += r.url().endsWith("/release") ? 1 : 0));
  await page.reload();
  await expect(main(page)).toContainText("Proposed");
  expect(reads).toBe(0);
});

for (const theme of THEMES) {
  for (const width of [390, 1280]) {
    test(`the bands and the window are readable and inside, ${theme}, ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await useTheme(page, theme);
      await answer(page, "owner", { ...STATE, waiting: [waiting(1, true), waiting(2, true)],
        request: request({ reason: "W".repeat(120) }) });
      await expect(page.getByTestId("release-asked")).toBeVisible();
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/band-${theme}-${width}.png` });
      await page.getByRole("button", { name: "Answer" }).click();
      expect(await unreadable(page)).toEqual([]);
      const body = page.locator("dialog[open] .dialog-body");
      expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/dialog-${theme}-${width}.png` });
    });
  }
}
