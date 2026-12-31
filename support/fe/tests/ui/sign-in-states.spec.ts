// Signed out, no access and sign-in unavailable (SIGN-3c) in a real browser, light and dark, against the built
// pages. GET /api/session is answered here with made-up people; nothing talks to a backend or to Google.
import { expect, test, type Page, type Route } from "@playwright/test";

import { sessionFor, type RoleName } from "./roles";

type Answer = { status: number; detail?: string };
const OK: Answer = { status: 200 };
const SIGNED_OUT: Answer = { status: 401, detail: "signed out" };
const NO_ACCESS: Answer = { status: 403, detail: "no access" };
const DOWN: Answer = { status: 503, detail: "sign-in unavailable" };

/** Answers GET /api/session with whatever `answer.now` is when the request comes; records the background mark. */
async function sessionAnswers(page: Page, first: Answer, role: RoleName = "agent") {
  const state = { now: first, background: [] as (string | null)[] };
  await page.route("**/api/session", (route: Route) => {
    state.background.push(route.request().headers()["x-background-refresh"] ?? null);
    const a = state.now;
    return a.status === 200
      ? route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(sessionFor(role)) })
      : route.fulfill({ status: a.status, contentType: "application/json", body: JSON.stringify({ detail: a.detail }) });
  });
  return state;
}

/** The tab is shown again: the page asks about the session (as a background refresh). */
async function backOnTab(page: Page): Promise<void> {
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
}

for (const theme of ["light", "dark"] as const) {
  test.describe(`${theme}`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((t) => window.localStorage.setItem("support-theme", t), theme);
    });

    test("signed out while the page is open: the signed-out screen, and Sign in comes back here", async ({ page }) => {
      const answers = await sessionAnswers(page, OK);
      await page.goto("/desk/faults");
      await page.getByTestId("account-button").waitFor();
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);

      answers.now = SIGNED_OUT;
      await backOnTab(page);
      const screen = page.locator("[data-state='signed-out']");
      await expect(screen).toBeVisible();
      await expect(screen.getByRole("heading", { level: 1 })).toHaveText("You are signed out");
      await expect(screen).toContainText("Sign in again to go back to Shared faults.");
      await expect(screen.locator("strong")).toHaveText("Shared faults");
      await expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
        "href",
        "/api/session/start?next=%2Fdesk%2Ffaults",
      );
      await expect(screen).toContainText("You sign in once for all your apps.");
      await expect(page.getByTestId("account-button")).toHaveCount(0);
      expect(answers.background.at(-1)).toBe("1");
    });

    test("signed out, then Back: the page name and the Sign in link follow the page", async ({ page }) => {
      const answers = await sessionAnswers(page, OK);
      await page.goto("/desk/");
      await page.getByTestId("account-button").waitFor();
      await page.locator("[data-menu='desk-faults']").click();
      await expect(page).toHaveURL(/\/desk\/faults$/);

      answers.now = SIGNED_OUT;
      await backOnTab(page);
      const screen = page.locator("[data-state='signed-out']");
      await expect(screen.locator("strong")).toHaveText("Shared faults");
      await page.goBack();
      await expect(page).toHaveURL(/\/desk\/$/);
      await expect(screen.locator("strong")).toHaveText("Tickets");
      await expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/api/session/start?next=%2Fdesk%2F");
      await page.goForward();
      await expect(screen.locator("strong")).toHaveText("Shared faults");
      await expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
        "href",
        "/api/session/start?next=%2Fdesk%2Ffaults",
      );
    });

    test("no app permission left while the page is open: the no access screen", async ({ page }) => {
      const answers = await sessionAnswers(page, OK);
      await page.goto("/desk/");
      await page.getByTestId("account-button").waitFor();
      answers.now = NO_ACCESS;
      await backOnTab(page);
      await expect(page.locator("[data-state='no-access']")).toContainText("You do not have access to Support Desk");
      await expect(page.locator("[data-state='no-access']")).toContainText("Your access to this app has ended.");
      await expect(page.getByTestId("account-button")).toHaveCount(0);
      await expect(page.getByTestId("ticket-queue")).toHaveCount(0);
    });

    test("sign-in unavailable, then no app permission left: the banner goes, no access shows", async ({ page }) => {
      await page.clock.install();
      const answers = await sessionAnswers(page, OK);
      await page.goto("/desk/");
      await page.getByTestId("account-button").waitFor();
      answers.now = DOWN;
      await backOnTab(page);
      await expect(page.locator("[data-sign-in='unavailable']")).toBeVisible();
      answers.now = NO_ACCESS;
      await page.locator("[data-sign-in='unavailable']").getByRole("button", { name: "Try again" }).click();
      await expect(page.locator("[data-state='no-access']")).toContainText("You do not have access to Support Desk");
      await expect(page.locator("[data-sign-in]")).toHaveCount(0);
      // The 30-second check has stopped: no more requests.
      const asked = answers.background.length;
      await page.clock.runFor(95_000);
      expect(answers.background.length).toBe(asked);
    });

    test("no app permission left: the no access screen", async ({ page }) => {
      await sessionAnswers(page, NO_ACCESS);
      await page.goto("/contracts/");
      const card = page.locator("[data-state='no-access']");
      await expect(card).toContainText("You do not have access to Contracts");
      await expect(card).toContainText("Your access to this app has ended.");
      await expect(page.getByRole("link", { name: "Go home" })).toHaveCount(0);
    });

    test("sign-in unavailable at the first load: Try again, then the page", async ({ page }) => {
      const answers = await sessionAnswers(page, DOWN);
      await page.goto("/desk/");
      const card = page.locator("[data-state='sign-in-unavailable']");
      await expect(card).toContainText("Sign-in is unavailable");
      answers.now = OK;
      await card.getByRole("button", { name: "Try again" }).click();
      await expect(page.getByTestId("account-button")).toBeVisible();
      await expect(card).toHaveCount(0);
    });

    test("test page: typed text stays and buttons that save are off until sign-in is back", async ({ page }) => {
      const answers = await sessionAnswers(page, OK);
      await page.goto("/ui-test/form");
      await page.getByTestId("account-button").waitFor();
      const saves = ["Start session", "Wait", "Resolve", "Mark as sent"];
      const reply = page.getByLabel("Reply to client");
      await reply.fill("We restarted the made-up connector and the list is back.");
      for (const name of saves) await expect(page.getByRole("button", { name })).toBeEnabled();

      answers.now = DOWN;
      await backOnTab(page);
      await expect(page.locator("[data-sign-in='unavailable']")).toBeVisible();
      await expect(reply).toHaveValue("We restarted the made-up connector and the list is back.");
      for (const name of saves) {
        const button = page.getByRole("button", { name });
        await expect(button).toBeDisabled();
        await expect(button).toHaveAttribute("title", "Saving is switched off until sign-in is back");
        await expect(button).toHaveAttribute("aria-describedby", "sign-in-down");
      }
      // Copying does not save, so it stays on; typing goes on too.
      await page.getByRole("button", { name: "Copy reply" }).click();
      await reply.press("End");
      await reply.pressSequentially(" Tonight we change the setting.");
      await page.getByRole("button", { name: "Resolve" }).click({ force: true });
      await expect(page.getByTestId("pressed")).toHaveText("copy");

      answers.now = OK;
      await page.locator("[data-sign-in='unavailable']").getByRole("button", { name: "Try again" }).click();
      await expect(page.locator("[data-sign-in='back']")).toBeVisible();
      await expect(reply).toHaveValue("We restarted the made-up connector and the list is back. Tonight we change the setting.");
      for (const name of saves) {
        await expect(page.getByRole("button", { name })).toBeEnabled();
        await expect(page.getByRole("button", { name })).not.toHaveAttribute("title", /./);
      }
      await page.getByRole("button", { name: "Mark as sent" }).click();
      await expect(page.getByTestId("pressed")).toHaveText("copy,sent");
    });

    test("sign-in unavailable while the page is open: the page stays, then sign-in is back", async ({ page }) => {
      const answers = await sessionAnswers(page, OK, "manager");
      await page.route("**/api/desk/decisions", (route) => route.fulfill({ json: { may_release: false, may_waive: false,
        may_ask_invoice: false, waiting: [], overdue: [], unpaid: null, waived: null, waived_totals: [],
        not_our_work: [] } }));
      await page.goto("/desk/decisions");
      await page.getByTestId("account-button").waitFor();
      const pageContent = page.locator("[data-testid='decisions-page']");
      await expect(pageContent).toBeVisible();
      // Marks the page's element, to prove the same one is still there afterwards (not drawn again), and adds a
      // text box to the real page with text typed in it.
      await pageContent.evaluate((e) => {
        e.setAttribute("data-kept", "yes");
        const box = document.createElement("textarea");
        box.setAttribute("aria-label", "Typed here");
        e.append(box);
      });
      await page.getByLabel("Typed here").fill("Made-up reply, typed before sign-in went down");

      answers.now = DOWN;
      await backOnTab(page);
      const down = page.locator("[data-sign-in='unavailable']");
      await expect(down).toBeVisible();
      await expect(down).toHaveAttribute("role", "alert");
      await expect(down).toContainText("We cannot check your sign-in right now");
      await expect(down).toContainText("What you typed stays here. Nothing can be saved until sign-in is back.");
      await expect(page.locator("[data-testid='decisions-page'][data-kept='yes']")).toBeVisible();
      await expect(page.getByLabel("Typed here")).toHaveValue("Made-up reply, typed before sign-in went down");
      await expect(page.getByTestId("account-button")).toBeVisible();

      // Try again while still down: the banner stays. The request is marked as a background refresh.
      const before = answers.background.length;
      await down.getByRole("button", { name: "Try again" }).click();
      await expect.poll(() => answers.background.length).toBe(before + 1);
      expect(answers.background.at(-1)).toBe("1");
      await expect(down).toBeVisible();

      answers.now = OK;
      await down.getByRole("button", { name: "Try again" }).click();
      const back = page.locator("[data-sign-in='back']");
      await expect(back).toBeVisible();
      await expect(back).toHaveAttribute("role", "status");
      await expect(back).toContainText("Sign-in is back");
      await expect(down).toHaveCount(0);
      await expect(page.locator("[data-testid='decisions-page'][data-kept='yes']")).toBeVisible();
      await expect(page.getByLabel("Typed here")).toHaveValue("Made-up reply, typed before sign-in went down");

      // "Sign-in is back" goes when another page is opened.
      await page.locator("[data-menu='desk-home']").click();
      await expect(page).toHaveURL(/\/desk\/$/);
      await expect(back).toHaveCount(0);
    });
  });
}

test("sign-in unavailable: checked again every 30 seconds without a click", async ({ page }) => {
  await page.clock.install();
  const answers = await sessionAnswers(page, OK, "manager");
  await page.goto("/desk/");
  await page.getByTestId("account-button").waitFor();
  answers.now = DOWN;
  await backOnTab(page);
  await expect(page.locator("[data-sign-in='unavailable']")).toBeVisible();
  answers.now = OK;
  await page.clock.runFor(30_000);
  await expect(page.locator("[data-sign-in='back']")).toBeVisible();
  expect(answers.background.at(-1)).toBe("1");
});

test("while ready, a 503 that is not about sign-in changes nothing", async ({ page }) => {
  const answers = await sessionAnswers(page, OK, "manager");
  await page.goto("/desk/");
  await page.getByTestId("account-button").waitFor();
  // While ready: an unrelated 503 on a check shows no banner. A new check starts only once the previous one has
  // finished (checks never overlap), so a third request proves the 503 was handled.
  answers.now = { status: 503, detail: "something else" };
  await backOnTab(page);
  await expect.poll(() => answers.background.length).toBe(2);
  answers.now = OK;
  await expect.poll(async () => {
    await backOnTab(page);
    return answers.background.length;
  }).toBeGreaterThanOrEqual(3);
  await expect(page.locator("[data-sign-in]")).toHaveCount(0);
  await expect(page.getByTestId("account-button")).toBeVisible();
});

test("while sign-in is unavailable, an unrelated 503 on Try again leaves the banner as it is", async ({ page }) => {
  const answers = await sessionAnswers(page, OK, "manager");
  await page.goto("/desk/");
  await page.getByTestId("account-button").waitFor();
  answers.now = DOWN;
  await backOnTab(page);
  const down = page.locator("[data-sign-in='unavailable']");
  await expect(down).toBeVisible();
  answers.now = { status: 503, detail: "something else" };
  await down.getByRole("button", { name: "Try again" }).click();
  await expect(down.getByRole("button", { name: "Try again" })).toBeEnabled();
  await expect(down).toBeVisible();
  await expect(page.locator("[data-sign-in='back']")).toHaveCount(0);
});
