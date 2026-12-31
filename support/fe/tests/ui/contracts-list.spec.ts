// The contract list (CON-1c) in a real browser. The API is answered here with made-up contracts.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const row = (n: number, status: string, name: string, cover: object, extra = {}) => ({
  id: `00000000-0000-4000-8000-0000000001${String(n).padStart(2, "0")}`, number: `AGR-2026-${String(n).padStart(4, "0")}`,
  status, client_id: `client-${n}`, client_name: name, sites: ["Main site"], products: ["Example PACS"],
  cover: { on: null, days: null, ...cover }, end_date: "2027-06-30" as string | null, total: "54000.00" as string | null,
  currency: "EGP", ...extra,
});
const ROWS = [
  row(7, "proposed", "Olive Example Clinic", { state: "none", note: "no_products" },
    { sites: [], products: [], end_date: null, total: null }),
  row(6, "agreed", "مركز المثال للأشعة", { state: "waiting", note: "waits_release" }, { sites: ["East", "West", "North"] }),
  row(5, "active", "A Very Long Made-up Name Of A Radiology Center That Does Not Fit On A Phone, East Branch",
    { state: "covered", note: "until", on: "2027-06-30" },
    { products: Array.from({ length: 30 }, (_, i) => `Example product with a rather long name ${i + 1}`), total: "910000.50" }),
  row(4, "active", "Cedar Example Hospital", { state: "ending", note: "ends_in", on: "2027-01-22", days: 25 }),
  row(3, "ended", "Sample Scan Center", { state: "none", note: "ended", on: "2026-11-30" }, { currency: "USD", total: "2400.00" }),
  row(2, "lost", "Palm Example Imaging", { state: "none", note: "lost" }),
  row(1, "cancelled", "Noor Example Dental", { state: "none", note: "cancelled", on: "2026-10-01" }),
];
const counts = (rows: typeof ROWS) => Object.fromEntries(
  ["proposed", "agreed", "active", "ended", "lost", "cancelled"].map((s) => [s, rows.filter((r) => r.status === s).length]));

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, options: { rows?: typeof ROWS; permissions?: string[]; status?: number } = {}) {
  const asked: { tab: string | null; text: string }[] = [];
  const session = sessionFor("officer");
  const rows = options.rows ?? ROWS;
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? session.permissions }));
  await page.route("**/api/agreements/search", (route) => {
    const wanted = route.request().postDataJSON() as { tab: string | null; text: string };
    asked.push(wanted);
    if (options.status) return json(route, {}, options.status);
    const shown = rows.filter((r) => (!wanted.tab || r.status === wanted.tab) &&
      `${r.number} ${r.client_name}`.toLowerCase().includes(wanted.text.toLowerCase()));
    return json(route, { counts: counts(rows), total: shown.length, rows: shown });
  });
  return asked;
}

const lines = (page: Page) => page.locator("tbody tr");
const search = (page: Page) => page.getByRole("searchbox", { name: "Search by contract number or client" });

test("each status with its cover words, amounts and dates", async ({ page }) => {
  await answer(page);
  await page.goto("/contracts/contracts");
  await expect(lines(page)).toHaveCount(7);
  for (const [n, words] of [
    [0, ["Proposed", "No site yet", "None yet", "Not covered", "no products yet", "No date yet", "Not priced"]],
    [1, ["Agreed", "3 sites", "Not covered yet", "waits for a manager to release it", "EGP 54,000"]],
    [2, ["Active", "+ 29 more", "until 30 June 2027", "EGP 910,000.50"]],
    [3, ["ends in 25 days, on 22 January 2027"]],
    [4, ["Ended", "contract ended on 30 November 2026", "USD 2,400"]],
    [5, ["Lost", "the deal was lost"]],
    [6, ["Cancelled", "contract cancelled on 1 October 2026"]],
  ] as const) {
    for (const word of words) await expect(lines(page).nth(n)).toContainText(word);
  }
  await expect(page.getByRole("status")).toHaveText("7 contracts");
});

test("tabs and search from the keyboard; the typed name stays out of the address", async ({ page }) => {
  const asked = await answer(page);
  await page.goto("/contracts/contracts");
  const tabs = page.getByTestId("contract-tabs");
  await expect(tabs.getByRole("button")).toHaveText(
    ["All 7", "Proposed 1", "Agreed 1", "Active 2", "Ended 1", "Lost 1", "Cancelled 1", "Paid jobs 0"]);
  await tabs.getByRole("button", { name: "Active" }).focus();
  await page.keyboard.press("Enter");
  await expect(lines(page)).toHaveCount(2);
  await expect(tabs.getByRole("button", { name: "Active" })).toHaveAttribute("aria-pressed", "true");
  await search(page).fill("cedar");
  await expect(lines(page)).toHaveCount(1);
  expect(asked.at(-1)).toEqual({ tab: "active", text: "cedar" });
  expect(page.url()).not.toContain("cedar");
  await search(page).fill("AGR-1999");
  await expect(page.getByText("No contract found for AGR-1999")).toBeVisible();
  await page.getByRole("button", { name: "Clear the search" }).click();
  await expect(lines(page)).toHaveCount(2);
});

test("no contracts yet, and a list that did not load", async ({ page }) => {
  await answer(page, { rows: [] });
  await page.goto("/contracts/contracts");
  await expect(page.getByText("No contracts yet")).toBeVisible();
  await page.unrouteAll();
  await answer(page, { status: 500 });
  await page.reload();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("without the permission there is no list and nothing is asked", async ({ page }) => {
  const asked = await answer(page, { permissions: ["contracts.client.read"] });
  await page.goto("/contracts/contracts");
  await expect(page.getByText("You do not have access to this page")).toBeVisible();
  expect(asked).toEqual([]);
});

test("the last two days of cover, and an agreement never released", async ({ page }) => {
  await answer(page, { rows: [
    row(3, "active", "Cedar Example Hospital", { state: "ending", note: "ends_in", on: "2027-01-02", days: 0 }),
    row(2, "active", "Olive Example Clinic", { state: "ending", note: "ends_in", on: "2027-01-03", days: 1 }),
    row(1, "agreed", "Sample Scan Center", { state: "none", note: "never_started", on: "2026-11-30" }),
  ] });
  await page.goto("/contracts/contracts");
  await expect(lines(page).nth(0)).toContainText("ends today, 2 January 2027");
  await expect(lines(page).nth(1)).toContainText("ends tomorrow, on 3 January 2027");
  await expect(lines(page).nth(2)).toContainText("never released, ended on 30 November 2026");
});

// The widest amount the server takes must show whole at every width; a clipped price reads as another price.
for (const width of [390, 768, 1024, 1280, 1440]) {
  test(`the largest total is not cut off at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await answer(page, { rows: ROWS.map((r) => ({ ...r, total: "999999999999.99" })) });
    await page.goto("/contracts/contracts");
    await expect(lines(page)).toHaveCount(7);
    const cut = await page.locator("tbody tr").evaluateAll((all) => all.filter((tr) => {
      const walker = document.createTreeWalker(tr, NodeFilter.SHOW_TEXT);
      const card = tr.closest(".card")!.getBoundingClientRect();
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const at = node.textContent!.indexOf("999.99");
        if (at < 0) continue;
        const range = document.createRange();
        range.setStart(node, at + 5);
        range.setEnd(node, at + 6);
        const last = range.getBoundingClientRect();
        return !(last.width > 0 && last.right <= card.right && last.left >= card.left);
      }
      return true; // the amount is not there at all
    }).length);
    expect(cut).toBe(0);
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/wide-${width}.png`, fullPage: true });
  });
}

for (const theme of THEMES) {
  for (const [size, width, height] of [["desktop", 1440, 900], ["phone", 390, 844]] as const) {
    test(`readable and inside the window, ${theme}, ${size}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await useTheme(page, theme);
      await answer(page);
      await page.goto("/contracts/contracts");
      await expect(lines(page)).toHaveCount(7);
      if (size === "phone") {
        await expect(page.getByTestId("contract-tabs")).toBeHidden();
        await page.getByRole("combobox", { name: "Status" }).click();
        await page.getByRole("option", { name: "Lost (1)" }).click();
        await expect(lines(page)).toHaveCount(1);
        await page.getByRole("combobox", { name: "Status" }).click();
        await page.getByRole("option", { name: "All (7)" }).click();
        await expect(lines(page)).toHaveCount(7);
      }
      expect(await unreadable(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/list-${theme}-${size}.png`, fullPage: true });
    });
  }
}
