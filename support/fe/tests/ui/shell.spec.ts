// The app shell (SIGN-6b) in a real browser, against the built pages served like pages.py does. GET /api/session
// is answered here with made-up people; nothing talks to a backend or to Google.
import { readFileSync } from "node:fs";

import { expect, test, type Page, type Route } from "@playwright/test";

import { HRFLOW, ROLES, sessionFor, type RoleName, type SessionReply } from "./roles";
import { PAGE_HEADERS } from "./serve.mjs";

async function answerSession(page: Page, reply: SessionReply | number, delayMs = 0): Promise<void> {
  await page.route("**/api/session", async (route: Route) => {
    if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
    return typeof reply === "number"
      ? route.fulfill({ status: reply, contentType: "application/json", body: JSON.stringify({ detail: "x" }) })
      : route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(reply) });
  });
}

/** Opens a page and, for a signed-in person, waits until the shell is drawn (GET /api/session is answered). */
async function open(page: Page, path: string, reply: SessionReply | number, delayMs = 0): Promise<void> {
  await answerSession(page, reply, delayMs);
  await page.goto(path);
  if (typeof reply !== "number") await page.getByTestId("account-button").waitFor();
}

const menuItems = (page: Page) => page.locator("[data-menu]");
const stripApps = (page: Page) => page.locator("nav[aria-label='Apps'] [data-app]");

// What each suggested role sees: the strip, and each app's menu (route names, in menu order).
const EXPECTED: Record<RoleName, { strip: string[]; contracts: string[]; desk: string[] }> = {
  agent: {
    strip: ["contracts", "desk"],
    contracts: ["contracts-home", "contracts-list", "contracts-renewals", "contracts-billing", "contracts-clients",
      "contracts-distributors", "contracts-import", "contracts-settings"],
    desk: ["desk-new", "desk-home", "desk-sites", "desk-faults"],
  },
  manager: {
    strip: ["contracts", "desk"],
    contracts: ["contracts-home", "contracts-list", "contracts-renewals", "contracts-waiting", "contracts-decisions", "contracts-billing", "contracts-clients",
      "contracts-distributors", "contracts-import", "contracts-settings"],
    desk: ["desk-new", "desk-home", "desk-sites", "desk-faults", "desk-decisions", "desk-settings"],
  },
  officer: {
    // desk.ticket.read alone opens Support Desk, the same rule as the backend's require_app.
    strip: ["contracts", "desk"],
    contracts: ["contracts-home", "contracts-list", "contracts-renewals", "contracts-billing", "contracts-clients",
      "contracts-distributors", "contracts-import", "contracts-settings"],
    desk: ["desk-home", "desk-sites", "desk-faults"],
  },
  viewer: {
    strip: ["contracts", "desk"],
    contracts: ["contracts-home", "contracts-list", "contracts-renewals", "contracts-billing", "contracts-clients",
      "contracts-distributors", "contracts-settings"],
    desk: ["desk-home", "desk-sites", "desk-faults"],
  },
};

test.describe("each suggested role sees the right menu", () => {
  for (const role of Object.keys(ROLES) as RoleName[]) {
    test(role, async ({ page }) => {
      await open(page, "/contracts/", sessionFor(role));
      await expect(page.getByTestId("account-button")).toHaveAccessibleName(/Mona Example/);
      expect(await stripApps(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-app")))).toEqual(
        EXPECTED[role].strip,
      );
      expect(await menuItems(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-menu")))).toEqual(
        EXPECTED[role].contracts,
      );

      await page.locator("[data-app='desk']").click();
      await expect(page).toHaveURL(/\/desk\/$/);
      await expect(page.getByRole("navigation", { name: "Support Desk menu" })).toBeVisible();
      expect(await menuItems(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-menu")))).toEqual(
        EXPECTED[role].desk,
      );
    });
  }
});

test("a custom role with one Desk key opens Desk on the page it may see", async ({ page }) => {
  await open(page, "/contracts/", sessionFor("viewer", { permissions: ["desk.release.manage"] }));
  // No Contracts key: no access there, and "Go home" leads to Desk's Settings.
  await expect(page.locator("[data-state='no-access']")).toContainText("You do not have access to Contracts");
  await expect(page.getByRole("link", { name: "Go home" })).toHaveAttribute("href", "/desk/settings");
  await expect(page.locator("[data-app='desk']")).toHaveAttribute("href", "/desk/settings");
  await page.locator("[data-app='desk']").click();
  await expect(page).toHaveURL(/\/desk\/settings$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings");
  await expect(page.locator("[data-state='no-access']")).toHaveCount(0);
  expect(await menuItems(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-menu")))).toEqual([
    "desk-settings",
  ]);
  // Opening /desk/ directly still says no access (the backend decides), and "Go home" leads to Settings.
  await page.goto("/desk/");
  await expect(page.locator("[data-state='no-access']")).toBeVisible();
  await expect(page.getByRole("link", { name: "Go home" })).toHaveAttribute("href", "/desk/settings");
});

test("no role line: only the name and initials", async ({ page }) => {
  await open(page, "/contracts/", sessionFor("manager"));
  await expect(page.getByTestId("account-button")).toHaveText("ME");
  await page.getByTestId("account-button").click();
  const panel = page.locator("#account-menu");
  await expect(panel).toContainText("Mona Example");
  for (const word of ["Manager", "Agent", "Officer", "Viewer", "role"]) await expect(panel).not.toContainText(word);
});

test.describe("HRFlow areas on the strip", () => {
  test("only the areas the token names, linking to HRFlow", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent", { hrflow_areas: ["hr", "finance"] }));
    expect(await stripApps(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-app")))).toEqual([
      "contracts", "desk", "finance", "hr",
    ]);
    await expect(page.locator("[data-app='finance']")).toHaveAttribute("href", `${HRFLOW}/#/finance`);
    await expect(page.locator("[data-app='hr']")).toHaveAttribute("href", `${HRFLOW}/#/hr`);
    await expect(page.locator("[data-app='payroll']")).toHaveCount(0);
    await expect(page.locator("[data-app='system']")).toHaveCount(0);
  });

  test("all four, in the design's order", async ({ page }) => {
    await open(page, "/desk/", sessionFor("manager", { hrflow_areas: ["system", "payroll", "hr", "finance"] }));
    expect(await stripApps(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-app")))).toEqual([
      "contracts", "desk", "finance", "payroll", "hr", "system",
    ]);
  });

  test("a slow session answer: the list is read only once the shell is drawn", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent", { hrflow_areas: ["payroll"] }), 1500);
    expect(await stripApps(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-app")))).toEqual([
      "contracts", "desk", "payroll",
    ]);
  });

  test("hidden when HRFlow's address is not set", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent", { hrflow_areas: ["hr", "finance"], hrflow_url: null }));
    await expect(stripApps(page)).toHaveCount(2);
  });

  test("an unknown name is not shown", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent", { hrflow_areas: ["hr", "admin"] }));
    expect(await stripApps(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-app")))).toEqual([
      "contracts", "desk", "hr",
    ]);
  });
});

test.describe("common states", () => {
  test("no access to the app", async ({ page }) => {
    await open(page, "/desk/", sessionFor("viewer", { permissions: ["contracts.client.read"] }));
    const state = page.locator("[data-state='no-access']");
    await expect(state).toContainText("You do not have access to Support Desk");
    await expect(page.getByRole("navigation", { name: "Support Desk menu" })).toHaveCount(0);
    await expect(stripApps(page)).toHaveCount(1);
    // This person may read clients, but not here: a client chosen in Support Desk would open another "no access".
    await expect(page.getByTestId("find-client")).toHaveCount(0);
    await page.keyboard.press("c");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(state.getByRole("link", { name: "Go home" })).toHaveAttribute("href", "/contracts/");
  });

  test("no access to a page of the app", async ({ page }) => {
    await open(page, "/contracts/billing", sessionFor("viewer", { permissions: ["contracts.client.read"] }));
    await expect(page.locator("[data-state='no-access']")).toContainText("You do not have access to this page");
    await expect(page.getByRole("link", { name: "Go home" })).toHaveAttribute("href", "/contracts/");
  });

  test("a page not planned yet shows the empty state", async ({ page }) => {
    await open(page, "/desk/decisions", sessionFor("manager"));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Decisions and unpaid");
    await expect(page.locator("[data-state='empty']")).toBeVisible();
    await expect(page.locator("[data-menu='desk-decisions']")).toHaveAttribute("aria-current", "page");
  });

  test("unknown address: not found", async ({ page }) => {
    await open(page, "/contracts/no-such-page", sessionFor("viewer"));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Page not found");
  });

  test("loading, then the page", async ({ page }) => {
    let release: () => void = () => {};
    const held = new Promise<void>((r) => (release = r));
    await page.route("**/api/session", async (route) => {
      await held;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(sessionFor("agent")) });
    });
    await page.goto("/contracts/");
    await expect(page.locator("[data-state='loading']")).toBeVisible();
    await expect(page.getByRole("status")).toHaveText("Loading");
    release();
    await expect(page.getByTestId("account-button")).toBeVisible();
    await expect(page.locator("[data-state='loading']")).toHaveCount(0);
  });

  test("error, and Try again", async ({ page }) => {
    let calls = 0;
    await page.route("**/api/session", (route) => {
      calls += 1;
      return calls === 1
        ? route.fulfill({ status: 503, body: "" })
        : route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(sessionFor("agent")) });
    });
    await page.goto("/desk/");
    await expect(page.getByRole("alert")).toContainText("The page did not load");
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByTestId("account-button")).toBeVisible();
  });

  test("no session: goes to sign-in and back to the same page", async ({ page }) => {
    await answerSession(page, 401);
    let started = "";
    await page.route("**/api/session/start?**", (route) => {
      started = route.request().url();
      return route.fulfill({ status: 200, contentType: "text/plain", body: "sign-in" });
    });
    await page.goto("/desk/faults?x=1");
    await expect.poll(() => started).not.toBe("");
    expect(new URL(started).searchParams.get("next")).toBe("/desk/faults?x=1");
  });
});

test.describe("keyboard", () => {
  test("skip link, account menu with Escape and focus return", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("manager"));
    await page.getByTestId("account-button").waitFor();
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main")).toBeFocused();

    const account = page.getByTestId("account-button");
    await account.focus();
    await page.keyboard.press("Enter");
    await expect(account).toHaveAttribute("aria-expanded", "true");
    await expect(page.locator("[data-theme-choice='light']")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.locator("[data-theme-choice='dark']")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.keyboard.press("Tab");
    await expect(page.locator("[data-sign-out='here']")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.locator("[data-sign-out='everywhere']")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(account).toHaveAttribute("aria-expanded", "false");
    await expect(page.locator("#account-menu")).toBeHidden();
    await expect(account).toBeFocused();
  });

  test("menu links work with Enter", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("viewer"));
    await page.locator("[data-menu='contracts-clients']").focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/contracts\/clients$/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clients");
    await expect(page).toHaveTitle("Clients · Contracts");
  });

  test("collapse the menu, kept after reload", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("viewer"));
    const nav = page.getByRole("navigation", { name: "Contracts menu" });
    await page.getByTestId("collapse").focus();
    await page.keyboard.press("Enter");
    await expect(nav).toHaveAttribute("data-collapsed", "true");
    await page.reload();
    await expect(nav).toHaveAttribute("data-collapsed", "true");
    await page.getByRole("button", { name: "Expand menu" }).click();
    await expect(nav).toHaveAttribute("data-collapsed", "false");
  });
});

test.describe("light and dark", () => {
  test("the choice is kept after reload", async ({ page }) => {
    await open(page, "/desk/", sessionFor("agent"));
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    const lightBg = await page.locator("body > *").first().evaluate((e) => getComputedStyle(e.firstElementChild!).backgroundColor);
    await page.getByTestId("account-button").click();
    await page.locator("[data-theme-choice='dark']").click();
    await expect(page.locator("[data-theme-choice='dark']")).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    const darkBg = await page.locator("body > *").first().evaluate((e) => getComputedStyle(e.firstElementChild!).backgroundColor);
    expect(darkBg).not.toBe(lightBg);
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByTestId("account-button").click();
    await page.locator("[data-theme-choice='light']").click();
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  });

  test("without a choice, the system setting decides", async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: "dark" });
    const page = await context.newPage();
    await open(page, "/contracts/", sessionFor("agent"));
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await context.close();
  });
});

test.describe("the design's screen sizes", () => {
  for (const size of [{ width: 1440, height: 900 }, { width: 1024, height: 768 }]) {
    test(`${size.width}x${size.height}: strip and menu side by side, nothing wider than the screen`, async ({ page }) => {
      await page.setViewportSize(size);
      await open(page, "/contracts/", sessionFor("manager", { hrflow_areas: ["finance", "payroll", "hr", "system"] }));
      await expect(page.getByRole("navigation", { name: "Apps" })).toBeVisible();
      await expect(page.getByRole("navigation", { name: "Contracts menu" })).toBeVisible();
      await expect(page.getByTestId("burger")).toBeHidden();
      await expect(page.getByTestId("account-button")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width);
    });
  }

  test("390x844: the menu is a drawer, Escape closes it and focus returns", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/desk/", sessionFor("agent", { hrflow_areas: ["hr"] }));
    const burger = page.getByTestId("burger");
    await expect(burger).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Apps" })).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

    await burger.focus();
    await page.keyboard.press("Enter");
    await expect(burger).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByRole("navigation", { name: "Apps" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Support Desk menu" })).toBeVisible();
    await expect(page.getByTestId("collapse")).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("navigation", { name: "Apps" })).toBeHidden();
    await expect(burger).toBeFocused();

    await burger.click();
    await page.locator("[data-menu='desk-faults']").click();
    await expect(page).toHaveURL(/\/desk\/faults$/);
    await expect(page.getByRole("navigation", { name: "Apps" })).toBeHidden();
  });

  test("phone to desktop with the drawer open: the page works again", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/contracts/", sessionFor("viewer"));
    await page.getByTestId("burger").click();
    await expect(page.getByRole("button", { name: "Close the menu" })).toBeVisible();
    await page.setViewportSize({ width: 1024, height: 768 });
    await expect(page.getByRole("button", { name: "Close the menu" })).toHaveCount(0);
    await expect(page.locator("main#main").locator("xpath=ancestor::*[@inert]")).toHaveCount(0);
    await page.getByTestId("account-button").click();
    await expect(page.locator("#account-menu")).toBeVisible();
    await page.keyboard.press("Escape");
    const nav = page.getByRole("navigation", { name: "Contracts menu" });
    await page.getByTestId("collapse").click();
    await expect(nav).toHaveAttribute("data-collapsed", "true");
  });

  test("390x844: the account menu fits the screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/contracts/", sessionFor("agent"));
    await page.getByTestId("account-button").click();
    const box = await page.locator("#account-menu").boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  });
});

// ---- sign-out (SIGN-4b) ----------------------------------------------------------------------------------------

type Ends = { here: number; everywhere: number };

/** Answers the two sign-out requests like the backend; `everywhere` is what /end-everywhere says. */
async function answerSignOut(page: Page, everywhere: "everywhere" | "here_only" | 500 = "everywhere"): Promise<Ends> {
  const ends: Ends = { here: 0, everywhere: 0 };
  await page.route("**/api/session/end", (route) => {
    ends.here += 1;
    expect(route.request().method()).toBe("POST");
    return route.fulfill({ status: 200, contentType: "application/json", body: '{"signed_out":"apps"}' });
  });
  await page.route("**/api/session/end-everywhere", (route) => {
    ends.everywhere += 1;
    expect(route.request().method()).toBe("POST");
    return typeof everywhere === "number"
      ? route.fulfill({ status: everywhere, contentType: "application/json", body: '{"detail":"x"}' })
      : route.fulfill({ status: 200, contentType: "application/json", body: `{"signed_out":"${everywhere}"}` });
  });
  return ends;
}

test.describe("sign-out", () => {
  test("Sign out: Contracts and Support are signed out, HRFlow is still signed in", async ({ page }) => {
    await open(page, "/contracts/clients", sessionFor("agent"));
    const ends = await answerSignOut(page);
    await page.getByTestId("account-button").click();
    await page.locator("[data-sign-out='here']").click();
    const card = page.locator("[data-signed-out='apps']");
    await expect(card).toBeVisible();
    await expect(card.getByRole("heading")).toHaveText("You signed out of Contracts and Support");
    await expect(card).toContainText("HRFlow is still signed in, so opening an app signs you in again.");
    await expect(card).toContainText("You sign in once for all your apps.");
    await expect(card.getByRole("link", { name: "Open again" })).toHaveAttribute(
      "href", "/api/session/start?next=%2Fcontracts%2Fclients");
    await expect(card.getByRole("link", { name: "Go to Home" })).toHaveAttribute("href", HRFLOW);
    await expect(page.getByTestId("account-button")).toHaveCount(0);
    expect(ends).toEqual({ here: 1, everywhere: 0 });
  });

  test("Sign out everywhere asks first; Cancel and Escape keep the person signed in", async ({ page }) => {
    await open(page, "/desk/", sessionFor("manager"));
    const ends = await answerSignOut(page);
    const account = page.getByTestId("account-button");
    await account.click();
    await page.locator("[data-sign-out='everywhere']").click();
    const dialog = page.getByRole("dialog", { name: "Sign out everywhere?" });
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("Every browser and phone, in every app.");
    await expect(dialog).toContainText(
      "Use this if you lost a device or used a shared computer. API tokens are not cancelled.");
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(dialog).toBeHidden();
    await expect(account).toBeFocused();
    await account.click();
    await page.locator("[data-sign-out='everywhere']").click();
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    expect(ends).toEqual({ here: 0, everywhere: 0 });
    await expect(page.getByTestId("account-button")).toBeVisible();
  });

  test("Sign out everywhere: the signed-out-everywhere card", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent"));
    const ends = await answerSignOut(page);
    await page.getByTestId("account-button").click();
    await page.locator("[data-sign-out='everywhere']").click();
    await page.getByTestId("sign-out-all-confirm").click();
    const card = page.locator("[data-signed-out='everywhere']");
    await expect(card.getByRole("heading")).toHaveText("You are signed out everywhere");
    await expect(card).toContainText("Every browser and every app. Your API tokens still work.");
    await expect(card.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href", "/api/session/start?next=%2Fcontracts%2F");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(ends).toEqual({ here: 0, everywhere: 1 });
  });

  test("HRFlow did not answer: signed out here only, and it says so", async ({ page }) => {
    await open(page, "/desk/", sessionFor("agent"));
    await answerSignOut(page, "here_only");
    await page.getByTestId("account-button").click();
    await page.locator("[data-sign-out='everywhere']").click();
    await page.getByTestId("sign-out-all-confirm").click();
    const card = page.locator("[data-signed-out='here_only']");
    await expect(card.getByRole("heading")).toHaveText("Signed out here only");
    await expect(card).toContainText(
      "HRFlow did not answer, so you may still be signed in elsewhere. Sign in and try again in a moment.");
    await expect(card).toContainText("Contracts and Support Desk in this browser are signed out.");
    await expect(card.getByRole("link", { name: "Try again" })).toBeVisible();
  });

  test("a failed request keeps the person signed in and says so", async ({ page }) => {
    await open(page, "/contracts/", sessionFor("agent"));
    await answerSignOut(page, 500);
    await page.getByTestId("account-button").click();
    await page.locator("[data-sign-out='everywhere']").click();
    await page.getByTestId("sign-out-all-confirm").click();
    const dialog = page.getByRole("dialog", { name: "Sign out everywhere?" });
    await expect(dialog.getByRole("alert")).toHaveText("Sign-out did not finish. Try again.");
    await expect(page.locator("[data-signed-out]")).toHaveCount(0);
  });

  test("390x844: the dialog and the card fit the screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "/contracts/", sessionFor("agent"));
    await answerSignOut(page);
    await page.getByTestId("account-button").click();
    await page.locator("[data-sign-out='everywhere']").click();
    for (const box of [await page.getByRole("dialog").boundingBox()]) {
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(390);
    }
    await page.getByTestId("sign-out-all-confirm").click();
    const box = await page.locator("[data-signed-out]").boundingBox();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  });
});

test("served with the same headers as pages.py, and the page runs under its CSP", async ({ page }) => {
  // The CSP is PAGE_CSP in app/request_checks.py; the other page headers are in app/pages.py.
  const checks = readFileSync(new URL("../../../be/app/request_checks.py", import.meta.url), "utf8");
  const start = checks.indexOf("PAGE_CSP = (");
  const csp = [...checks.slice(start, checks.indexOf(")", start)).matchAll(/"([^"]*)"/g)].map((m) => m[1]).join("");
  expect(csp).toBe(PAGE_HEADERS["Content-Security-Policy"]);
  const pages = readFileSync(new URL("../../../be/app/pages.py", import.meta.url), "utf8");
  for (const [name, value] of Object.entries(PAGE_HEADERS)) {
    if (name !== "Content-Security-Policy") expect(pages).toContain(`"${name}": "${value}"`);
  }
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await answerSession(page, sessionFor("manager", { hrflow_areas: ["hr"] }));
  await page.route("**/api/dashboard", (route) =>
    route.fulfill({ json: { today: "2026-12-27", covered: 0, not_covered: 0, ending: 0, attention: [] } }));
  const response = await page.goto("/contracts/");
  expect(response?.headers()["content-security-policy"]).toBe(PAGE_HEADERS["Content-Security-Policy"]);
  await expect(page.getByTestId("account-button")).toBeVisible();
  expect(errors).toEqual([]);
});

test("pages use the whole width, as HRFlow's do", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 900 });
  await open(page, "/contracts/clients", sessionFor("officer"));
  const search = (await page.getByTestId("client-search").boundingBox())!;
  const add = (await page.getByTestId("new-client").boundingBox())!;
  const main = (await page.locator("main").boundingBox())!;
  expect(search.x - main.x).toBe(28);
  expect(main.x + main.width - (add.x + add.width)).toBe(28);
});
