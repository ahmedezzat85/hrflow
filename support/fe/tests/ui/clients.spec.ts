// The search box, the Clients page and the client page (CLI-1b) in a real browser. The API is answered here with
// made-up clients; nothing talks to a backend.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const row = (n: number, name: string, extra = {}) => ({
  id: `00000000-0000-4000-8000-00000000000${n}`, name, name_ar: null as string | null, city: "Giza" as string | null,
  phone: `+20 100 000 000${n}` as string | null, main_contact: "Dr. Main Example" as string | null, archived: false, ...extra,
});
const CEDAR = row(1, "Cedar Example Hospital", { name_ar: "مستشفى الأرز" });
const OLIVE = row(2, "Olive Example Clinic", { phone: null });
const LONG = row(3, "A Very Long Made-up Name Of A Radiology Center That Does Not Fit On A Phone At All, East Branch");
const site = (n: number, name: string) => ({ id: `site-${n}`, name, city: "Giza", address: `${n} Example Road`,
  time_zone: "Africa/Cairo", note: n === 1 ? "Ring the bell" : null });
const contact = (name: string, extra = {}) => ({ id: `contact-${name}`, name, job_title: "Director", phone: "+20 100 000 0009",
  email: null, is_main: false, site: null, ...extra });
const pageOf = (client: ReturnType<typeof row>, extra = {}) => ({
  id: client.id, name: client.name, name_ar: client.name_ar, city: client.city, phone: client.phone, legal_name: null,
  tax_number: null, address: "3 Example Road", note: "Open from 9 to 5.", archived_at: null as string | null,
  archived_by: null as string | null, sites: [site(1, "Main site")], contacts: [contact("Dr. Main Example", { is_main: true })],
  ...extra,
});
const TWO_SITES = { sites: [site(1, "Clinic wing"), site(2, "East wing")],
  contacts: [contact("Dr. Main Example", { is_main: true }), contact("Eng. East Example", { site: "East wing" })] };
const PAGES = [pageOf(CEDAR, TWO_SITES), pageOf(OLIVE), pageOf(LONG)];
const FOUND: Record<string, ReturnType<typeof row>[]> = {
  "": [CEDAR, OLIVE, LONG], example: [OLIVE, CEDAR], cedar: [CEDAR], "0100 000 0001": [CEDAR],
};

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

interface Seen { searches: string[]; opened: string[]; urls: string[] }

async function answer(page: Page, options: { added?: unknown[]; permissions?: string[] } = {}): Promise<Seen> {
  const seen: Seen = { searches: [], opened: [], urls: [] };
  const session = sessionFor("agent");
  page.on("request", (r) => seen.urls.push(r.url()));
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? session.permissions }));
  await page.route("**/api/clients/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/clients/", "");
    const known = PAGES.find((p) => p.id === path);
    if (path === "added-last") {
      return json(route, options.added ?? [
        { ...CEDAR, added_at: "2027-01-05T08:12:00Z", added_by: "Omar Example" },
        { ...LONG, added_at: "2027-01-04T08:12:00Z", added_by: null },
        { ...OLIVE, added_at: "2026-12-24T08:12:00Z", added_by: "Omar Example" },
      ]);
    }
    if (path.endsWith("/opened")) {
      seen.opened.push(path.replace("/opened", ""));
      return route.fulfill({ status: 204 });
    }
    return known ? json(route, known) : json(route, { detail: "not found" }, 404);
  });
  await page.route("**/api/clients/search", (route) => {
    const { text } = route.request().postDataJSON() as { text: string };
    seen.searches.push(text);
    const clients = FOUND[text.toLowerCase()] ?? [];
    return json(route, { total: clients.length, clients });
  });
  await page.clock.setFixedTime("2027-01-05T10:00:00Z");
  return seen;
}

/** Holds back the answers for this client: each call of `held[n]` lets answer n go. A dropped question is no error. */
async function hold(page: Page, id: string, body: (n: number) => unknown): Promise<(() => Promise<void>)[]> {
  const held: (() => Promise<void>)[] = [];
  await page.route(`**/api/clients/${id}`, (route) => {
    const n = held.length + 1;
    held.push(() => json(route, body(n)).catch(() => undefined));
  });
  return held;
}

const field = (page: Page) => page.getByTestId("client-search");
const options = (page: Page) => page.getByRole("option");
const results = (page: Page) => page.getByTestId("client-results");
const picked = async (page: Page) => JSON.parse((await page.getByTestId("picked").textContent()) ?? "") as unknown;
const highlighted = (page: Page) => page.locator("[role='option'][aria-selected='true']");

test.describe("Find a client in Support Desk", () => {
  test("from the keyboard alone: C, arrows, Enter; the page opens and is remembered as opened", async ({ page }) => {
    const seen = await answer(page);
    await page.goto("/desk/");
    await page.getByTestId("find-client").waitFor();
    await page.keyboard.press("c");
    await expect(page.getByRole("dialog", { name: "Find a client" })).toBeVisible();
    await expect(field(page)).toBeFocused();
    await expect(results(page)).toContainText("Opened last");
    await expect(options(page)).toHaveCount(3);
    await expect(highlighted(page)).toContainText("Cedar Example Hospital");
    await page.keyboard.press("ArrowDown");
    await expect(highlighted(page)).toContainText("Olive Example Clinic");
    await expect(highlighted(page)).toContainText("Giza · Dr. Main Example");
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("ArrowUp");
    await expect(highlighted(page)).toContainText("A Very Long");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/desk/clients/${CEDAR.id}$`));
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 2 })).toContainText("Cedar Example Hospital");
    await expect.poll(() => seen.opened).toEqual([CEDAR.id]);
  });

  test("a combobox for screen readers: the field names its list and the highlighted row", async ({ page }) => {
    await answer(page);
    await page.goto("/desk/");
    await page.getByTestId("find-client").click();
    const box = page.getByRole("combobox", { name: "Find a client" });
    await expect(options(page)).toHaveCount(3);
    await expect(box).toHaveAttribute("aria-expanded", "true");
    const list = page.getByRole("listbox");
    await expect(box).toHaveAttribute("aria-controls", (await list.getAttribute("id"))!);
    await page.keyboard.press("ArrowDown");
    await expect(box).toHaveAttribute("aria-activedescendant", (await highlighted(page).getAttribute("id"))!);
    await expect(page.getByTestId("client-search-keys")).toContainText("move");
  });

  test("Escape clears the text first, then closes, and the focus goes back", async ({ page }) => {
    await answer(page);
    await page.goto("/desk/");
    await page.getByTestId("find-client").click();
    await field(page).fill("cedar");
    await expect(results(page)).toContainText("1 client");
    await page.keyboard.press("Escape");
    await expect(field(page)).toHaveValue("");
    await expect(results(page)).toContainText("Opened last");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByTestId("find-client")).toBeFocused();
  });

  test("C typed in a field is a letter, and without the permission there is no button and no key", async ({ page }) => {
    await answer(page, { permissions: ["desk.ticket.read"] });
    await page.goto("/desk/");
    await page.getByTestId("account-button").waitFor();
    await expect(page.getByTestId("find-client")).toHaveCount(0);
    await page.keyboard.press("c");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.goto(`/desk/clients/${CEDAR.id}`);
    await expect(page.locator("[data-state='no-access']")).toBeVisible();
    await expect(page.getByTestId("client-page")).toHaveCount(0);
  });

  test("on a phone the window fills the screen, long rows are cut, and no keys are shown", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await answer(page);
    await page.goto("/desk/");
    await page.getByTestId("find-client").click();
    await expect(options(page)).toHaveCount(3);
    expect(await page.getByRole("dialog").boundingBox()).toEqual({ x: 0, y: 0, width: 390, height: 844 });
    const name = options(page).nth(2).locator("span.truncate").first();
    expect(await name.evaluate((e) => [getComputedStyle(e).textOverflow, e.scrollWidth > e.clientWidth])).toEqual(["ellipsis", true]);
    expect(await page.getByRole("dialog").evaluate((e) => e.scrollWidth)).toBeLessThanOrEqual(390);
    await expect(page.getByTestId("client-search-keys")).toBeHidden();
  });
});

test.describe("the answers of the search box", () => {
  test("a slow answer never replaces a newer one, and Enter never takes a row of an older text", async ({ page }) => {
    await answer(page);
    let release: () => void = () => undefined;
    const slow = new Promise<void>((r) => (release = r));
    const asked: string[] = [];
    await page.route("**/api/clients/search", async (route) => {
      const { text } = route.request().postDataJSON() as { text: string };
      asked.push(text);
      if (text === "example") await slow;
      const clients = FOUND[text] ?? [];
      await json(route, { total: clients.length, clients }).catch(() => undefined); // dropped by the page: fine
    });
    await page.goto("/contracts/clients");
    await field(page).fill("example");
    await expect.poll(() => asked).toEqual(["example"]);
    await expect(results(page)).toContainText("Searching…");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/contracts\/clients$/);
    await field(page).fill("cedar");
    await expect(options(page)).toHaveCount(1);
    release();
    await page.waitForTimeout(300);
    await expect(results(page)).toContainText("1 client");
    await expect(options(page)).toContainText(["Cedar Example Hospital"]);
    await expect(options(page).locator("mark")).toHaveText("Cedar");
  });

  test("nobody found, too many found, and a failed search with Try again", async ({ page }) => {
    await answer(page);
    await page.goto("/contracts/clients");
    await field(page).fill("nothing like it");
    await expect(results(page)).toContainText("No client found");
    await field(page).fill("0100 000 0099");
    await expect(results(page)).toContainText("No client has this number");
    await expect(page.getByTestId("client-add")).toHaveCount(0);
    let fail = true;
    await page.route("**/api/clients/search", (route) =>
      fail ? json(route, { detail: "x" }, 500) : json(route, { total: 53, clients: [CEDAR, OLIVE] }));
    await field(page).fill("many");
    await expect(results(page)).toContainText("The search did not work.");
    fail = false;
    await results(page).getByRole("button", { name: "Try again" }).click();
    await expect(results(page)).toContainText("53 clients. The first 2 are shown, so type more.");
  });

  test("the typed text is in no address, title or storage", async ({ page }) => {
    const seen = await answer(page);
    await page.goto("/contracts/clients");
    await field(page).fill("cedar");
    await expect(options(page)).toHaveCount(1);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("client-page")).toBeVisible();
    expect(seen.searches).toEqual(["cedar"]);
    const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, history.state, location.href]));
    for (const text of [...seen.urls, kept, await page.title()]) expect(text.toLowerCase()).not.toContain("cedar");
  });
});

test.describe("choosing a client in a form", () => {
  test("the site is asked only when the client has several", async ({ page }) => {
    await answer(page);
    await page.goto("/ui-test/picker");
    await field(page).fill("example");
    await expect(options(page).first()).toContainText("Olive Example Clinic");
    await page.keyboard.press("Enter");
    await expect.poll(() => picked(page)).toEqual({ client: OLIVE.id, site: "site-1", added: null });
    await expect(page.getByText("Which site?")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Change" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(field(page)).toBeFocused();
    await field(page).fill("cedar");
    await expect(options(page).first()).toContainText("Cedar");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("group", { name: "Which site?" }).getByRole("radio")).toHaveCount(2);
    expect(await picked(page)).toEqual({ client: CEDAR.id, site: null, added: null });
    await page.keyboard.press("Tab");
    await page.keyboard.press("ArrowDown");
    await expect.poll(() => picked(page)).toEqual({ client: CEDAR.id, site: "site-2", added: null });
  });

  test("late answers about sites: Change, then the same client again, and an answer after Change", async ({ page }) => {
    await answer(page);
    const held = await hold(page, OLIVE.id, (n) => pageOf(OLIVE, { sites: [site(n, "Main site")] }));
    await page.goto("/ui-test/picker");
    const chooseOlive = async () => {
      await field(page).fill("example");
      await expect(options(page).first()).toContainText("Olive Example Clinic");
      await page.keyboard.press("Enter");
    };
    await chooseOlive();
    await expect.poll(() => held.length).toBe(1);
    await page.getByRole("button", { name: "Change" }).click();
    await chooseOlive();
    await expect.poll(() => held.length).toBe(2);
    await held[0]!();
    await page.waitForTimeout(300);
    expect(await picked(page)).toEqual({ client: OLIVE.id, site: null, added: null });
    await held[1]!();
    await expect.poll(() => picked(page)).toEqual({ client: OLIVE.id, site: "site-2", added: null });

    await page.getByRole("button", { name: "Change" }).click();
    await chooseOlive();
    await expect.poll(() => held.length).toBe(3);
    await page.getByRole("button", { name: "Change" }).click();
    await held[2]!();
    await page.waitForTimeout(300);
    expect(await picked(page)).toEqual({ client: null, site: null, added: null });
  });

  test("a number that finds nobody: the box asks for the name and keeps the number", async ({ page }) => {
    await answer(page);
    await page.goto("/ui-test/picker");
    await field(page).fill("0100 000 0001");
    await expect(options(page)).toHaveCount(1); // found by phone: nothing to add
    await field(page).fill("0100 000 0099");
    await expect(highlighted(page)).toContainText("Add a client with 0100 000 0099");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("combobox", { name: "Name of the new client" })).toHaveValue("");
    await expect(page.getByTestId("kept-phone")).toHaveText("Phone of the new client: 0100 000 0099");
    await field(page).fill("New Example Clinic");
    await expect(highlighted(page)).toContainText("Add “New Example Clinic” as new");
    await page.keyboard.press("Enter");
    expect(await picked(page)).toMatchObject({ client: null, added: { name: "New Example Clinic", phone: "0100 000 0099" } });
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("kept-phone")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("kept-phone")).toHaveCount(0);
  });

  test("with clients found, Add as new is the last row", async ({ page }) => {
    await answer(page);
    await page.goto("/ui-test/picker");
    await field(page).fill("example");
    await expect(options(page)).toHaveCount(3);
    await expect(highlighted(page)).toContainText("Olive");
    await page.keyboard.press("ArrowUp");
    await expect(highlighted(page)).toContainText("Add “example” as new");
  });
});

test.describe("the Clients page of Contracts", () => {
  test("the clients added last, until something is typed", async ({ page }) => {
    await answer(page);
    await page.goto("/contracts/clients");
    const rows = page.getByRole("row");
    await expect(rows).toHaveCount(4);
    await expect(rows.nth(1)).toContainText(/Cedar Example Hospital.*Giza.*Today \d\d:12\s+· Omar Example/);
    await expect(rows.nth(2)).toContainText(/Yesterday\s*View/); // who added it is not known: only the date
    await expect(rows.nth(3)).toContainText("24 Dec 2026");
    await expect(results(page)).toHaveText("");
    await field(page).fill("cedar");
    await expect(page.getByText("Added last")).toHaveCount(0);
    await field(page).fill("");
    await page.getByRole("link", { name: "View Olive Example Clinic" }).click();
    await expect(page).toHaveURL(new RegExp(`/contracts/clients/${OLIVE.id}$`));
  });

  test("no clients yet, and a page that did not load", async ({ page }) => {
    await answer(page, { added: [] });
    await page.goto("/contracts/clients");
    await expect(page.locator("[data-state='empty']")).toContainText("No clients yet");
    await page.route("**/api/clients/added-last", (route) => json(route, { detail: "x" }, 500));
    await page.reload();
    await expect(page.locator("[data-state='error']")).toBeVisible();
    await page.unroute("**/api/clients/added-last");
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator("[data-state='empty']")).toBeVisible();
  });
});

test.describe("the client page", () => {
  test("both apps open the same page", async ({ page }) => {
    const seen = await answer(page);
    const shown: string[] = [];
    for (const app of ["contracts", "desk"]) {
      await page.goto(`/${app}/clients/${CEDAR.id}`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Client");
      await expect(page).toHaveTitle(`Client · ${app === "contracts" ? "Contracts" : "Support Desk"}`);
      const sections = page.getByTestId("client-page").locator("section");
      await expect(sections).toHaveCount(3);
      shown.push((await sections.allInnerTexts()).join("\n"));
    }
    expect(shown[0]).toBe(shown[1]);
    for (const text of ["Phone: +20 100 000 0009", "Site: East wing", "Ring the bell", "Eng. East Example", "All sites", "Main contact", "3 Example Road", "Not set"]) {
      expect(shown[0]).toContain(text);
    }
    await expect.poll(() => seen.opened).toEqual([CEDAR.id, CEDAR.id]);
    await page.goto("/desk/clients");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Page not found");
  });

  test("late answers: A, then B, then Back to A shows only what the newest question got", async ({ page }) => {
    const seen = await answer(page);
    const held = await hold(page, OLIVE.id, (n) => pageOf(OLIVE, { note: `Answer ${n}` }));
    await page.goto(`/desk/clients/${OLIVE.id}`);
    await expect.poll(() => held.length).toBe(1);
    await page.getByTestId("find-client").click();
    await expect(options(page)).toHaveCount(3);
    await page.keyboard.press("Enter");
    const client = page.getByTestId("client-page");
    await expect(client).toContainText("Cedar Example Hospital");
    await page.goBack();
    await expect.poll(() => held.length).toBe(2);
    await held[0]!(); // the first answer for A, while the second question for A is on its way
    await page.waitForTimeout(300);
    await expect(client).toHaveCount(0);
    expect(seen.opened).toEqual([CEDAR.id]);
    await held[1]!();
    await expect(client).toContainText("Answer 2");
    await expect.poll(() => seen.opened).toEqual([CEDAR.id, OLIVE.id]);
  });

  test("leaving the page before the answer: the client does not count as opened", async ({ page }) => {
    const seen = await answer(page);
    const held = await hold(page, OLIVE.id, () => pageOf(OLIVE));
    await page.goto("/contracts/clients");
    await page.getByRole("link", { name: "View Olive Example Clinic" }).click();
    await expect.poll(() => held.length).toBe(1);
    await page.goBack();
    await expect(page.getByRole("row")).toHaveCount(4);
    await held[0]!();
    await page.waitForTimeout(300);
    expect(seen.opened).toEqual([]);
  });

  test("the Clients item stays marked in the menu, and the trail goes back", async ({ page }) => {
    await answer(page);
    await page.goto(`/contracts/clients/${OLIVE.id}`);
    await expect(page.locator("[data-menu='contracts-clients']")).toHaveAttribute("aria-current", "true");
    await page.getByRole("navigation", { name: "Where you are" }).getByRole("link", { name: "Clients" }).click();
    await expect(page).toHaveURL(/\/contracts\/clients$/);
  });

  test("one site is not shown; an archived client says who and when; an unknown one is not found", async ({ page }) => {
    const seen = await answer(page);
    await page.goto(`/contracts/clients/${OLIVE.id}`);
    await expect(page.getByTestId("client-page")).not.toContainText("Main site");
    await expect(page.getByRole("heading", { name: "Sites" })).toHaveCount(0);
    await page.route(`**/api/clients/${OLIVE.id}`, (route) =>
      json(route, pageOf(OLIVE, { archived_at: "2026-12-28T10:00:00Z", archived_by: "Omar Example", contacts: [] })));
    await page.reload();
    await expect(page.getByTestId("client-archived")).toHaveText("By Omar Example on 28 December 2026. It is hidden from search and nothing can be changed until it is restored.");
    await expect(page.getByTestId("client-page")).toContainText("No contacts yet");
    await expect.poll(() => seen.opened.length).toBe(2);
    await page.goto("/contracts/clients/unknown");
    await expect(page.locator("[data-state='empty']")).toContainText("Client not found");
    expect(seen.opened).toHaveLength(2);
  });
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        // Ids 1 to 5: every colour of the initials.
        await answer(page, { added: [1, 2, 3, 4, 5].map((n) => ({ ...row(n, `Colour ${n} Example`), added_at: "2027-01-04T08:12:00Z", added_by: "Omar Example" })) });
        const problems: Record<string, string[]> = {};
        const check = async (name: string) => {
          expect(await page.evaluate(() => document.documentElement.scrollWidth), name).toBeLessThanOrEqual(width);
          problems[name] = await unreadable(page);
        };
        await page.goto("/contracts/clients");
        await expect(page.getByRole("row")).toHaveCount(6);
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        await check("Clients page");
        await field(page).fill("example");
        await expect(options(page)).toHaveCount(2);
        await check("search");
        await page.goto(`/desk/clients/${CEDAR.id}`);
        await expect(page.getByTestId("client-page")).toBeVisible();
        await check("client page");
        await page.getByTestId("find-client").click();
        await expect(options(page)).toHaveCount(3);
        await check("Find a client");
        await page.goto("/ui-test/picker");
        await field(page).fill("0100 000 0099");
        await expect(options(page)).toHaveCount(1);
        await page.keyboard.press("Enter");
        await field(page).fill("cedar");
        await expect(options(page)).toHaveCount(2);
        await check("add as new");
        await options(page).first().click();
        await expect(page.getByRole("radio")).toHaveCount(2);
        await check("which site");
        expect(problems).toEqual(Object.fromEntries(Object.keys(problems).map((name) => [name, []])));
      });
    }
  }

  test("the check itself finds each kind of problem", async ({ page }) => {
    await page.setContent(`<body style="background:#fff;color:#000;font-size:16px">
      <p>Fine</p><p style="color:#8f9cc2">Faint</p><p style="opacity:.4">See-through</p><p style="font-size:11px">Small</p>
      <p style="background:linear-gradient(red,blue)">Gradient</p>
      <label>Weak <input style="border:1px solid #ccc;background:#fff"></label>
      <label>Good <input placeholder="Pale" style="border:1px solid #7f8db6;background:#fff"></label>
      <style>::placeholder { color: #bbb }</style></body>`);
    const found = (await unreadable(page)).join("\n");
    for (const text of ['text contrast 2.73, under 4.5: <p> "Faint"', '<p> "See-through"', 'text of 11px, under 12px: <p> "Small"',
      'gradient: <p> "Gradient"', 'under 3: <input> "Weak"', 'under 4.5: <input> "Pale"']) expect(found).toContain(text);
    expect(found).not.toContain("Fine");
    expect(found).not.toContain('"Good"');
    expect(found.split("\n")).toHaveLength(6);
  });
});
