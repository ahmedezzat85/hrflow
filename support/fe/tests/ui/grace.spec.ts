// Giving grace (CON-5a) in a real browser, from a contract's page and from the client page, with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const CLIENT = "00000000-0000-4000-8000-000000000001";
const ID = "00000000-0000-4000-8000-000000000501";
const NAME = "A Very Long Made-up Name Of A Radiology Center That Does Not Fit On A Phone, East Branch";
const LONG = "Example Enterprise Archive with Long-Term Image Storage and Teleradiology Add-on";
const state = { state: "none", note: "ended", on: "2027-01-22", days: null };
const line = (n: number) => ({
  id: `line-${n}`, site_id: "s1", site_name: "Main site", product_id: `p${n}`,
  product_name: `${LONG} ${n}`, start_date: "2026-01-23", end_date: "2027-01-22", amount: null, cover: state,
  grace_from: null as string | null, grace_until: null as string | null,
});
const CONTRACT = {
  id: ID, number: "AGR-2026-0252", version: 3, status: "active", client_id: CLIENT, client_name: NAME,
  billed_to_id: null, billed_to_name: null, owner_id: "staff-1", owner_name: "Dina Example", follow_up_on: null,
  currency: "EGP", pricing: "total", total: "72000.00", start_date: "2026-01-23", end_date: "2027-01-22", cover: state,
  sla_policy_name: null, closed_reason: null, closed_by_name: null, closed_on: null, lines: [line(1), line(2)],
  history: [{ on: "2026-01-18", kind: "agreed", by: "Dina Example" }],
};
const cover = (n: number, extra: object = {}) => ({
  entitlement_id: `cover-${n}`, line_id: `line-${n}`, version: 1, agreement_id: ID as string | null,
  agreement_number: "AGR-2026-0252" as string | null, site_name: "Main site", product_name: `${LONG} ${n}`,
  ends_on: "2027-01-22", earliest_until: "2027-01-23", latest_until: "2027-02-21", given: null as object | null,
  ended: false, ...extra,
});
const given = { until: "2027-02-21", by: "Hany Example", at: "2026-12-27T10:00:00Z" };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function serve(page: Page, covers: ReturnType<typeof cover>[], manager = true) {
  const session = sessionFor("officer");
  const permissions = manager ? [...new Set([...session.permissions, "contracts.cover.release"])]
    : session.permissions.filter((p) => p !== "contracts.cover.release");
  const server = { covers, asked: 0, sent: [] as unknown[], reply: { status: 200, detail: "" }, capped: null as string | null, pageFails: false };
  await page.route("**/api/session", (r) => json(r, { ...session, permissions }));
  await page.route("**/api/grace**", (r) => {
    if (r.request().method() === "GET") {
      server.asked += 1;
      return json(r, { longest_days: 30, covers: server.covers });
    }
    server.sent.push(r.request().postDataJSON());
    if (server.reply.status !== 200) return json(r, { detail: server.reply.detail }, server.reply.status);
    const { until } = r.request().postDataJSON() as { until: string };
    server.covers = server.covers.map((one) => ({ ...one, given: { ...given, until: server.capped ?? until } }));
    return json(r, { longest_days: 30, covers: server.covers });
  });
  return server;
}

async function contractPage(page: Page, covers = [cover(1), cover(2)], manager = true) {
  const server = await serve(page, covers, manager);
  // As the server says it: once given, each line's grace is on the page, and the term is as it was.
  await page.route("**/api/agreements/*/page", (r) => {
    const lines = CONTRACT.lines.map((one) => {
      const until = (server.covers.find((c) => c.line_id === one.id)?.given as { until: string } | null)?.until ?? null;
      return { ...one, grace_from: until && "2027-01-23", grace_until: until };
    });
    return server.pageFails ? json(r, {}, 500) : json(r, { ...CONTRACT, lines });
  });
  await page.route("**/api/agreements/*/files", (r) => json(r, { files: [] }));
  await page.route("**/api/agreements/*/release**", (r) =>
    json(r, { version: 3, started_before: true, waiting: [], request: null, kept: null }));
  await page.goto(`/contracts/contracts/${ID}`);
  return server;
}

async function clientPage(page: Page, covers: ReturnType<typeof cover>[]) {
  const server = await serve(page, covers);
  const client = {
    id: CLIENT, name: "River Example Clinic", name_ar: null, legal_name: null, tax_number: null, address: null,
    city: "Giza", phone: null, note: null, archived_at: null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
    added_by: "Omar Example", version: 1, contacts: [],
    sites: [{ id: "s1", name: "Main site", city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 }],
    products: [1, 2].map((n) => ({ id: `line-${n}`, site_id: "s1", product_id: `p${n}`, product_name: `${LONG} ${n}`,
      product_archived: false, bought: "direct", distributor: null, installed_on: null, version: 1 })),
  };
  await page.route("**/api/products", (r) => json(r, { products: [] }));
  await page.route(`**/api/clients/${CLIENT}**`, (r) => (r.request().url().endsWith("/opened")
    ? r.fulfill({ status: 204 }) : json(r, client)));
  await answerCover(page, () => ({ day: "2027-01-05", contracts: [], billed_to: [], manage: [],
    lines: [1, 2].map((n) => ({ line_id: `line-${n}`, result: "not_covered", reason_code: "ended", kind: "annual",
      agreement_number: "AGR-2026-0252", covered_until: null, starts_on: null, ended_on: "2027-01-01",
      refused_on: null })) }));
  await page.goto(`/contracts/clients/${CLIENT}`);
  return server;
}

const button = (page: Page) => page.getByRole("button", { name: "Give grace", exact: true });
const dialog = (page: Page) => page.getByRole("dialog");
const form = (page: Page) => page.getByTestId("grace-form");
const save = (page: Page) => dialog(page).getByRole("button", { name: "Give grace" });
const until = (page: Page) => form(page).getByLabel("Keep covered until");

test("a manager gives grace to all the contract's covers, and must say why", async ({ page }) => {
  const server = await contractPage(page);
  await button(page).click();
  for (const words of [`${LONG} 1`, `${LONG} 2`, "22 January 2027", "30 days", "21 February 2027"]) {
    await expect(form(page)).toContainText(words);
  }
  await expect(until(page)).toHaveValue("2027-02-21");
  await until(page).fill("2027-02-22");
  await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
  await save(page).click();
  await expect(form(page)).toContainText("Choose a date from the range shown.");
  await until(page).fill("2027-02-01");
  await form(page).getByRole("textbox", { name: "Why" }).fill("  ");
  await save(page).click();
  await expect(form(page)).toContainText("Write the reason.");
  expect(server.sent).toEqual([]);
  await form(page).getByRole("textbox", { name: "Why" }).fill(" Renewal agreed ");
  await save(page).click();
  await expect(dialog(page)).toBeHidden();
  expect(server.sent).toEqual([{ until: "2027-02-01", reason: "Renewal agreed",
    covers: [{ entitlement_id: "cover-1", version: 1 }, { entitlement_id: "cover-2", version: 1 }] }]);
  await expect(page.getByRole("status")).toContainText("It cannot be given again for:");
  await expect(page.getByRole("status")).toContainText(`Main site · ${LONG} 2: covered until 1 February 2027.`);
  // Given once: the button now only says so.
  await button(page).click();
  await expect(page.getByTestId("grace-used")).toContainText("Hany Example gave grace on 27 December 2026.");
  await expect(page.getByTestId("grace-used")).toContainText(`${LONG} 2: until 1 February 2027`);
  await expect(save(page)).toHaveCount(0);
});

test("the days said are the server's, and each line keeps them after a reload", async ({ page }) => {
  const server = await contractPage(page);
  server.capped = "2027-01-28"; // a renewal had cut it
  await button(page).click();
  await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
  await save(page).click();
  await expect(page.getByRole("status")).toContainText(`${LONG} 1: covered until 28 January 2027.`);
  await expect(page.getByTestId("contract-page")).not.toContainText("21 February 2027");
  await page.reload();
  await expect(page.getByTestId("term-label")).toContainText("Grace does not extend it");
  await expect(page.getByTestId("line-grace")).toHaveCount(2);
  await expect(page.getByTestId("line-grace").first()).toHaveText("Grace: covered from 23 January 2027 until 28 January 2027.");
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/reload.png` });
});

test("cover the answer says nothing of is not claimed", async ({ page }) => {
  const server = await contractPage(page);
  server.capped = "2027-01-22"; // not one day of it counts
  await button(page).click();
  await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
  await save(page).click();
  await expect(page.getByRole("status")).toContainText("Look at each product's cover");
  await expect(page.getByRole("status")).not.toContainText("covered until");
});

for (const status of [200, 500]) {
  test(`no cover from before is shown when the page cannot be read after an answer of ${status}`, async ({ page }) => {
    const server = await contractPage(page);
    server.reply = { status, detail: "" };
    await button(page).click();
    await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
    server.pageFails = true;
    await save(page).click();
    await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    await expect(page.getByTestId("contract-page")).toHaveCount(0);
    server.pageFails = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByTestId("contract-page")).toBeVisible();
    await expect(page.getByTestId("line-grace")).toHaveCount(status === 200 ? 2 : 0);
  });
}

test("a refusal is said in the window, and it cannot be sent again", async ({ page }) => {
  const server = await contractPage(page);
  server.reply = { status: 422, detail: "already renewed" };
  await button(page).click();
  await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
  await save(page).click();
  await expect(form(page)).toContainText("A renewal already covers these days.");
  await expect(form(page)).toContainText("30 days");
  await expect(save(page)).toBeDisabled();
});

test("without the right to release there is no button and nothing is asked", async ({ page }) => {
  const server = await contractPage(page, [cover(1)], false);
  await expect(page.getByTestId("contract-page")).toContainText("AGR-2026-0252");
  await expect(button(page)).toHaveCount(0);
  expect(server.asked).toBe(0);
});

test("on the client page each product offers it; one that ended says so", async ({ page }) => {
  const free = cover(1, { agreement_id: null, agreement_number: null, ends_on: "2027-01-01",
    earliest_until: "2027-01-05", latest_until: "2027-01-31", ended: true });
  const server = await clientPage(page, [free]);
  await expect(page.getByRole("button", { name: /^Give grace/ })).toHaveCount(1);
  await page.getByRole("button", { name: /^Give grace/ }).click();
  await expect(dialog(page)).toContainText(`River Example Clinic · Main site · ${LONG} 1`);
  await expect(form(page)).toContainText("Cover ended");
  await expect(form(page)).not.toContainText("A renewal replaces it");
  await form(page).getByRole("textbox", { name: "Why" }).fill("Payment in January");
  await save(page).click();
  await expect(dialog(page)).toBeHidden();
  await expect(page.getByTestId("client-page")).toContainText(`${LONG} 1: covered until 31 January 2027.`);
  await expect(page.getByRole("button", { name: /^Give grace/ })).toHaveCount(0);
  expect(server.sent).toHaveLength(1);
});

for (const theme of THEMES) {
  for (const width of [1280, 390]) {
    test(`readable, ${theme}, ${width} wide`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await useTheme(page, theme);
      await contractPage(page);
      const shot = async (name: string) => {
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/grace-${name}-${theme}-${width}.png` });
      };
      await button(page).click();
      await expect(form(page)).toBeVisible();
      await shot("form");
      expect(await unreadable(page)).toEqual([]);
      const body = dialog(page).locator(".dialog-body");
      expect(await body.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
      await form(page).getByRole("textbox", { name: "Why" }).fill("Renewal agreed");
      await save(page).click();
      await expect(page.getByRole("status")).toContainText("Grace given");
      await shot("done");
      expect(await unreadable(page)).toEqual([]);
    });
  }
}
