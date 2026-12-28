// "Supported products" (CLI-4) in a real browser, against the built pages. The API is answered here with made-up
// people and products; nothing talks to a backend.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type SessionReply } from "./roles";

interface Row {
  id: string;
  name: string;
  code: string;
  is_supported: boolean;
  included_in_subscription: boolean;
  invoice_as: { id: string; name: string; code: string; archived: boolean } | null;
  version: number;
}

const row = (id: string, name: string, more: Partial<Row> = {}): Row => ({
  id, name, code: `EX-${id}`, is_supported: false, included_in_subscription: false, invoice_as: null, version: 0, ...more,
});
const OLD = { id: "9", name: "Example Old Server", code: "EX-9", archived: true };
const products = (): Row[] => [
  row("1", "Example Cloud", { is_supported: true, included_in_subscription: true, version: 2 }),
  row("2", "Example Reporting", { is_supported: true, invoice_as: OLD, version: 1 }),
  row("3", "Example Worklist", { invoice_as: { id: "1", name: "Example Cloud", code: "EX-1", archived: false } }),
];

/** Answers the session and the product API. `state` can change during a test; the bodies of the saves are kept. */
async function open(page: Page, person: SessionReply = sessionFor("agent"), first: Partial<{ list: Row[]; status: number }> = {}) {
  const state = {
    list: first.list ?? products(), status: first.status ?? 200, saveStatus: 204, reads: 0,
    saves: [] as { path: string; body: unknown }[], onSave: () => {},
    refusal: { detail: "changed by someone else", saved_by: "Other Example", minutes_ago: 4 } as Record<string, unknown>,
    held: null as Promise<void> | null,
  };
  const json = (route: Route, status: number, body: unknown) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/session", (route) => json(route, 200, person));
  await page.route("**/api/products", (route) => {
    state.reads += 1;
    return state.status === 200 ? json(route, 200, { products: state.list }) : json(route, state.status, { detail: "x" });
  });
  await page.route("**/api/products/*/settings", async (route) => {
    const request = route.request();
    state.saves.push({ path: `${request.method()} ${new URL(request.url()).pathname}`, body: request.postDataJSON() });
    state.onSave();
    if (state.held) await state.held;
    return state.saveStatus === 204 ? route.fulfill({ status: 204 }) : json(route, state.saveStatus, state.saveStatus === 409 ? state.refusal : { detail: "x" });
  });
  await page.goto("/contracts/settings");
  await page.getByTestId("account-button").waitFor();
  return state;
}

const change = (page: Page, name: string) => page.getByRole("button", { name: `Change settings of ${name}` });
const settingsWindow = (page: Page) => page.getByRole("dialog", { name: "Support settings" });
const cell = (page: Page, id: string, setting: string) =>
  page.locator(`[data-product='${id}'] [data-setting='${setting}']`);
const supports = (page: Page) => settingsWindow(page).getByRole("checkbox", { name: "We support this" });
const included = (page: Page) => settingsWindow(page).getByRole("checkbox", { name: "Support is included" });
// The hidden <select> behind the dropdown holds the value.
const invoiceAs = (page: Page) => settingsWindow(page).locator('select[name="invoice_as"]');
const notSaved = (page: Page) => page.getByTestId("not-saved");

for (const theme of ["light", "dark"] as const) {
  test(`the list shows HRFlow's products and the three settings (${theme})`, async ({ page }) => {
    await page.addInitScript((t) => window.localStorage.setItem("support-theme", t), theme);
    await open(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(page.getByRole("heading", { name: "Supported products" })).toBeVisible();
    await expect(page.getByText("Add a new one there, under Finance, Settings, Products.")).toBeVisible();
    await expect(page.getByRole("columnheader")).toHaveText(["Product", "We support this",
      "Support is included in the subscription", "Invoice its support as", "Actions"]);
    await expect(page.getByRole("rowheader")).toHaveText([/^Example Cloud\s*EX-1$/, /Reporting/, /Worklist/]);
    await expect(cell(page, "1", "supported")).toContainText("Yes");
    await expect(cell(page, "1", "included")).toContainText("Yes");
    await expect(cell(page, "1", "invoice-as")).toContainText("Itself");
    await expect(cell(page, "3", "supported")).toContainText("No");
    await expect(cell(page, "3", "invoice-as")).toContainText("Example Cloud");
    await expect(cell(page, "2", "invoice-as")).toContainText("Archived in HRFlow. Choose another.");
    await expect(page.getByRole("button", { name: /add/i })).toHaveCount(0);
  });
}

test("a reader sees the list and cannot change it", async ({ page }) => {
  await open(page, sessionFor("viewer", { permissions: ["contracts.client.read", "contracts.sla.manage"] }));
  await expect(cell(page, "1", "supported")).toContainText("Yes");
  await expect(page.getByRole("button", { name: /^Change/ })).toHaveCount(0);
  await expect(page.getByRole("columnheader")).toHaveCount(4);
});

test("a person with only another settings permission does not see the products", async ({ page }) => {
  const state = await open(page, sessionFor("viewer", { permissions: ["contracts.sla.manage"] }));
  await expect(page.locator("[data-page='contracts-settings']")).toBeVisible();
  expect(state.reads).toBe(0);
});

test("a save sends the three settings with the version, and the list shows what is stored", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Worklist").click();
  await expect(settingsWindow(page)).toContainText("Example Worklist");
  await supports(page).check();
  await included(page).check();
  await invoiceAs(page).selectOption({ label: "Itself" });
  state.onSave = () => { state.list[2] = row("3", "Example Worklist", { is_supported: true, included_in_subscription: true, version: 1 }); };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await expect(settingsWindow(page)).toBeHidden();
  expect(state.saves).toEqual([{ path: "PUT /api/products/3/settings",
    body: { is_supported: true, included_in_subscription: true, invoice_as_product_id: null, version: 0 } }]);
  await expect(cell(page, "3", "supported")).toContainText("Yes");
  await expect(cell(page, "3", "invoice-as")).toContainText("Itself");
  await expect(change(page, "Example Worklist")).toBeFocused();
});

test("the choices are the other active products; an archived one is shown with a warning", async ({ page }) => {
  await open(page);
  await change(page, "Example Reporting").click();
  await expect(invoiceAs(page).locator("option")).toHaveText(
    ["Itself", "Example Old Server (archived)", "Example Cloud", "Example Worklist"]);
  await expect(invoiceAs(page)).toHaveValue("9");
  const warning = settingsWindow(page).getByText("This product was archived in HRFlow. Choose another before the next invoice.");
  await expect(warning).toBeVisible();
  await invoiceAs(page).selectOption("1");
  await expect(warning).toBeHidden();
  await expect(invoiceAs(page).locator("option", { hasText: "(archived)" })).toBeDisabled(); // no way back to it

  await settingsWindow(page).getByRole("button", { name: "Cancel" }).click();
  await change(page, "Example Cloud").click();
  await expect(invoiceAs(page).locator("option")).toHaveText(["Itself", "Example Reporting", "Example Worklist"]);
});

const savedValues = (page: Page) => settingsWindow(page).locator("[data-saved-value]");

test("someone else saved first: who and what is shown, the own input is kept and can be saved again", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Worklist").click();
  await supports(page).check();
  await invoiceAs(page).selectOption("2");
  state.saveStatus = 409;
  state.onSave = () => { state.list[2] = row("3", "Example Worklist", { included_in_subscription: true, version: 1 }); };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await expect(notSaved(page)).toBeFocused();
  await expect(notSaved(page)).toContainText("Not saved. Someone else changed this");
  await expect(notSaved(page)).toContainText(
    "Other Example saved this 4 minutes ago. Your text is still here. Check the marked fields, then save again.");
  await expect(savedValues(page)).toHaveText(["Other Example saved: Yes", "Other Example saved: Itself"]);
  await expect(included(page)).toHaveAccessibleDescription(/Other Example saved: Yes/);
  await expect(supports(page)).toBeChecked();
  await expect(included(page)).toBeChecked(); // not touched here, so the other person's choice stays
  await expect(invoiceAs(page)).toHaveValue("2");

  state.saveStatus = 204;
  state.onSave = () => {};
  await settingsWindow(page).getByRole("button", { name: "Save again" }).click();
  await expect(settingsWindow(page)).toBeHidden();
  expect(state.saves[1].body).toEqual({ is_supported: true, included_in_subscription: true, invoice_as_product_id: "2", version: 1 });
});

for (const [saved_by, minutes_ago, text] of [
  [null, 0, "This was saved just now."], [null, null, "This was saved by someone else."],
  ["Other Example", 1, "saved this 1 minute ago."], ["Other Example", 125, "saved this 2 hours ago."],
  ["Other Example", 1500, "saved this 1 day ago."]] as const) {
  test(`who saved first: ${text}`, async ({ page }) => {
    const state = await open(page);
    await change(page, "Example Worklist").click();
    state.saveStatus = 409;
    state.refusal = { detail: "changed by someone else", saved_by, minutes_ago };
    state.onSave = () => { state.list[2] = { ...state.list[2], is_supported: true, version: 1 }; };
    await settingsWindow(page).getByRole("button", { name: "Save" }).click();
    await expect(notSaved(page)).toContainText(text);
    await expect(savedValues(page)).toHaveText([saved_by ? "Other Example saved: Yes" : "Now saved: Yes"]);
  });
}

test("more than one save lies between: the values are shown without the name of who saved first", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Worklist").click();
  state.saveStatus = 409; // names the person who saved version 1; version 2 is stored before the list is read again
  state.onSave = () => { state.list[2] = { ...state.list[2], is_supported: true, version: 2 }; };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await expect(notSaved(page)).toContainText("Other Example saved this 4 minutes ago.");
  await expect(savedValues(page)).toHaveText(["Now saved: Yes"]);
});

test("both chose the same: that setting is not marked", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Worklist").click();
  await supports(page).check();
  state.saveStatus = 409;
  state.onSave = () => { state.list[2] = { ...state.list[2], is_supported: true, version: 1 }; };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await expect(notSaved(page)).toContainText("Your text is still here. You can save again.");
  await expect(savedValues(page)).toHaveCount(0);
  await expect(supports(page)).toBeChecked();
});

test("while a save is on its way nothing can be changed", async ({ page }) => {
  const state = await open(page);
  let answer = () => {};
  state.held = new Promise((done) => { answer = done; });
  await change(page, "Example Worklist").click();
  await supports(page).check();
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  for (const field of [supports(page), included(page), invoiceAs(page)]) await expect(field).toBeDisabled();
  await expect(settingsWindow(page).getByRole("button", { name: "Save" })).toBeDisabled();
  state.saveStatus = 500;
  answer();
  await expect(notSaved(page)).toBeVisible();
  for (const field of [supports(page), included(page), invoiceAs(page)]) await expect(field).toBeEnabled();
  await expect(supports(page)).toBeChecked();
});

test("after a conflict, Discard my changes leaves what the other person saved", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Worklist").click();
  await included(page).check();
  state.saveStatus = 409;
  state.onSave = () => { state.list[2] = row("3", "Example Worklist", { is_supported: true, version: 1 }); };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await settingsWindow(page).getByRole("button", { name: "Discard my changes" }).click();
  await expect(settingsWindow(page)).toBeHidden();
  await expect(cell(page, "3", "supported")).toContainText("Yes");
  await expect(cell(page, "3", "included")).toContainText("No");
  expect(state.saves).toHaveLength(1);
  await change(page, "Example Worklist").click();
  await expect(notSaved(page)).toHaveCount(0);
  await expect(included(page)).not.toBeChecked();
});

test("a chosen product that was archived meanwhile is refused, and the rest of the input stays", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Cloud").click();
  await included(page).uncheck();
  await invoiceAs(page).selectOption("3");
  state.saveStatus = 422;
  state.onSave = () => { state.list = state.list.slice(0, 2); };
  await settingsWindow(page).getByRole("button", { name: "Save" }).click();
  await expect(notSaved(page)).toContainText("is no longer active in HRFlow. Choose another.");
  await expect(invoiceAs(page)).toHaveValue("");
  await expect(invoiceAs(page).locator("option")).toHaveText(["Itself", "Example Reporting"]);
  await expect(included(page)).not.toBeChecked();
});

for (const [status, text] of [[404, "no longer active in HRFlow"], [403, "do not have permission"],
  [500, "Check your connection"]] as const) {
  test(`a save answered ${status} says why and keeps the window open`, async ({ page }) => {
    const state = await open(page);
    await change(page, "Example Cloud").click();
    await supports(page).uncheck();
    state.saveStatus = status;
    await settingsWindow(page).getByRole("button", { name: "Save" }).click();
    await expect(notSaved(page)).toContainText(text);
    await expect(supports(page)).not.toBeChecked();
    await expect(settingsWindow(page).getByRole("button", { name: "Save" })).toBeEnabled();
  });
}

test("a list that does not load can be tried again; no products and no access say so", async ({ page }) => {
  const state = await open(page, sessionFor("agent"), { status: 500 });
  await expect(page.locator("[data-state='error']")).toBeVisible();
  state.status = 200;
  state.list = [];
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator("[data-state='empty']")).toContainText("Add products in HRFlow");
  state.status = 403;
  await page.reload();
  await expect(page.locator("[data-state='no-access']")).toBeVisible();
});

test("a product without a name is shown by its code, and one without both still has a label", async ({ page }) => {
  await open(page, sessionFor("agent"), { list: [row("1", " "), row("2", "", { code: "" })] });
  await expect(page.getByRole("rowheader")).toHaveText(["EX-1", "Product without a name"]);
  await expect(change(page, "Product without a name")).toBeVisible();
});

test("with the keyboard: Enter opens, Space changes, Escape closes without saving", async ({ page }) => {
  const state = await open(page);
  await change(page, "Example Cloud").focus();
  await page.keyboard.press("Enter");
  await supports(page).focus();
  await page.keyboard.press("Space");
  await expect(supports(page)).not.toBeChecked();
  await page.keyboard.press("Escape");
  await expect(settingsWindow(page)).toBeHidden();
  await expect(change(page, "Example Cloud")).toBeFocused();
  expect(state.saves).toHaveLength(0);
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`the list and the window are readable, ${theme}, ${width}px`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      const state = await open(page);
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.locator("[data-product]")).toHaveCount(3);
      expect(await unreadable(page), "list").toEqual([]);
      await change(page, "Example Reporting").click(); // with the warning about an archived product
      await expect(settingsWindow(page).getByText("This product was archived in HRFlow.")).toBeVisible();
      expect(await unreadable(page), "window").toEqual([]);
      await invoiceAs(page).selectOption("3");
      state.saveStatus = 409;
      state.onSave = () => { state.list[1] = row("2", "Example Reporting", { is_supported: false, version: 2 }); };
      await settingsWindow(page).getByRole("button", { name: "Save" }).click();
      await expect(notSaved(page)).toBeVisible();
      await expect(savedValues(page).first()).toBeVisible();
      await expect(settingsWindow(page).getByRole("button", { name: "Save again" })).toBeEnabled();
      expect(await unreadable(page), "someone else saved first").toEqual([]);
    });
  }
}

test("on a phone nothing is cut off and each value has its label", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await open(page, sessionFor("agent"), { list: [row("1", "Example".repeat(12), { invoice_as: OLD }), ...products().slice(1)] });
  await expect(cell(page, "1", "supported").getByText("We support this")).toBeVisible();
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(await overflow()).toBe(0);
  await change(page, "Example Reporting").click();
  await expect(settingsWindow(page).getByRole("button", { name: "Save" })).toBeInViewport();
  const box = await settingsWindow(page).boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(360);
});
