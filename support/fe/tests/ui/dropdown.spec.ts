// The dropdown of Contracts and Support Desk looks and works like HRFlow's: its own list, not the browser's. Tried on
// "Invoice its support as" of Supported products.
import { expect, test, type Page } from "@playwright/test";

import { sessionFor } from "./roles";

const product = (id: string, name: string) => ({
  id, name, code: `EX-${id}`, is_supported: false, included_in_subscription: false, invoice_as: null, version: 0,
});
const PRODUCTS = [product("1", "Example Cloud"), product("2", "Example Reporting"), product("3", "Example Worklist")];

async function open(page: Page, theme = "light") {
  await page.addInitScript((t) => localStorage.setItem("support-theme", t), theme);
  await page.route("**/api/session", (r) => r.fulfill({ json: sessionFor("officer") }));
  await page.route("**/api/products", (r) => r.fulfill({ json: { products: PRODUCTS } }));
  await page.goto("/contracts/settings");
  await page.getByRole("button", { name: "Change settings of Example Cloud" }).click();
}

const dialog = (page: Page) => page.getByRole("dialog", { name: "Support settings" });
const box = (page: Page) => dialog(page).getByRole("combobox", { name: "Invoice its support as" });
const list = (page: Page) => page.getByRole("listbox");
const value = (page: Page) => dialog(page).locator('select[name="invoice_as"]');

test("the list is the page's own, under the field and as wide, and a click chooses", async ({ page }) => {
  await open(page);
  await expect(box(page)).toHaveText("Itself");
  await box(page).click();
  await expect(box(page)).toHaveAttribute("aria-expanded", "true");
  await expect(list(page).getByRole("option")).toHaveText(["Itself", "Example Reporting", "Example Worklist"]);
  await expect(list(page).getByRole("option", { name: "Itself" })).toHaveAttribute("aria-selected", "true");
  const field = (await box(page).boundingBox())!;
  const shown = (await list(page).boundingBox())!;
  expect(Math.round(shown.width)).toBe(Math.round(field.width));
  expect(Math.round(shown.x)).toBe(Math.round(field.x));
  await expect(list(page)).toHaveCSS("border-radius", /px/);
  await list(page).getByRole("option", { name: "Example Worklist" }).click(); // above the window, not under it
  await expect(list(page)).toHaveCount(0);
  await expect(box(page)).toHaveText("Example Worklist");
  await expect(value(page)).toHaveValue("3");
  await expect(box(page)).toBeFocused();
});

test("keyboard: arrows, type a name, Enter; Escape closes only the list", async ({ page }) => {
  await open(page);
  await box(page).focus();
  await page.keyboard.press("ArrowDown");
  await expect(list(page)).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(value(page)).toHaveValue("2");
  await page.keyboard.press("Enter");
  await page.keyboard.type("example w");
  await page.keyboard.press("Enter");
  await expect(value(page)).toHaveValue("3");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Escape");
  await expect(list(page)).toHaveCount(0);
  await expect(dialog(page)).toBeVisible();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(list(page)).toHaveCount(0);
  await expect(value(page)).toHaveValue("3");
});

test("a click elsewhere closes the list", async ({ page }) => {
  await open(page);
  await box(page).click();
  await dialog(page).getByRole("heading", { name: "Support settings" }).click();
  await expect(list(page)).toHaveCount(0);
  await expect(dialog(page)).toBeVisible();
});

for (const theme of ["light", "dark"]) {
  test(`on a phone the list fits the screen and each choice is large enough for a finger, ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 640 });
    await open(page, theme);
    await box(page).click();
    const shown = (await list(page).boundingBox())!;
    expect(shown.x).toBeGreaterThanOrEqual(0);
    expect(shown.x + shown.width).toBeLessThanOrEqual(390);
    expect(shown.y).toBeGreaterThanOrEqual(0);
    expect(shown.y + shown.height).toBeLessThanOrEqual(640);
    for (const option of await list(page).getByRole("option").all()) expect((await option.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  });
}
