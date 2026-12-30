// Contracts and Support Desk look like HRFlow (LOOK-1): the values measured on HRFlow's User accounts and Bills pages at
// 1440px, on the built pages. The API is answered here with made-up data.
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { unlike } from "./look";
import { THEMES, unreadable, useTheme, type Theme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const ARABIC = "مستشفى الأرز التجريبي للأشعة";
const CLIENT = {
  id: ID, name: "Cedar Example Hospital", name_ar: ARABIC, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: "+20 100 000 0001", note: null, archived_at: null, archived_by: null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1,
  sites: ["Main site", "East wing"].map((name, n) => ({ id: `s${n}`, name, city: "Giza", address: null, time_zone: "Africa/Cairo", note: null, version: 1 })),
  contacts: [{ id: "c1", name: "د. منى المثال", job_title: "Director", phone: "+20 100 000 0009", email: null, is_main: true, site_id: null, site: null, version: 1 },
    { id: "c2", name: "Sami Example", job_title: null, phone: null, email: null, is_main: false, site_id: null, site: null, version: 1 }],
  products: [{ id: "l1", site_id: "s0", product_id: "1", product_name: "Example Cloud", product_archived: false, bought: "distributor",
    distributor: { id: "d1", name: "Sample Trade", city: "Giza", archived: false }, installed_on: "2026-03-14", version: 1 }],
};
const PRODUCTS = [
  { id: "1", name: "Example Cloud", code: "EX-1", is_supported: true, included_in_subscription: true, invoice_as: null, version: 1 },
  { id: "2", name: "Example Worklist", code: "EX-2", is_supported: false, included_in_subscription: false, invoice_as: null, version: 1 },
];

const COVER = {
  day: "2027-01-05", billed_to: ["Sample Trade"],
  lines: [{ line_id: "l1", result: "covered", reason_code: "active", kind: "annual", agreement_number: "CT-2027-001", covered_until: "2027-12-31", starts_on: "2027-01-01", ended_on: null, refused_on: null }],
  contracts: [{ id: "k1", number: "CT-2027-001", start_date: "2027-01-01", end_date: "2027-12-31", status: "active", sites: ["Main site"] }],
};

const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function open(page: Page, theme: Theme, path: string): Promise<void> {
  const session = sessionFor("agent");
  const permissions = [...new Set([...session.permissions, "contracts.client.read", "contracts.client.write", "contracts.settings.manage"])];
  await useTheme(page, theme);
  await answerCover(page, () => COVER);
  await page.route("**/api/session", (r) => json(r, { ...session, permissions }));
  await page.route("**/api/time-zones", (r) => json(r, [{ id: "Africa/Cairo", offset_minutes: 120 }]));
  await page.route("**/api/products", (r) => json(r, { products: PRODUCTS }));
  await page.route("**/api/agreements/clients", (r) => json(r, { total: 1, rows: [{ ...CLIENT, client_id: CLIENT.id,
    main_contact: null, stands: "contract", number: "AGR-2026-0001", until: "2027-06-30", follow_up_on: null }] }));
  await page.route("**/api/clients/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/opened")) return r.fulfill({ status: 204 });
    return json(r, path.endsWith("/search") ? { total: 0, clients: [], exact: false } : CLIENT);
  });
  await page.goto(path);
  await page.getByTestId("account-button").waitFor();
}

const style = (at: Locator, ...names: string[]) =>
  at.first().evaluate((el, all) => all.map((n) => getComputedStyle(el).getPropertyValue(n)).join(" | "), names);
const font = (at: Locator) => at.first().evaluate((el) => {
  const s = getComputedStyle(el);
  return `${s.fontFamily.split(",")[0]!.replace(/"/g, "")} ${s.fontSize} ${s.fontWeight}`;
});
const box = async (at: Locator) => (await at.first().boundingBox())!;
/** The colour of a token of tokens.css, in this theme. */
const token = (page: Page, name: string) => page.evaluate((n) => {
  const probe = document.body.appendChild(document.createElement("i"));
  probe.style.setProperty("color", `var(${n})`);
  const colour = getComputedStyle(probe).color;
  probe.remove();
  return colour;
}, name);

async function frame(page: Page): Promise<void> {
  expect(await font(page.locator("header h1"))).toBe("Sora 16px 700");
  expect((await box(page.locator("header"))).height).toBe(52);
  expect((await box(page.getByRole("navigation", { name: "Apps" }))).width).toBe(68);
  expect((await box(page.locator("main"))).x).toBe(300);
  expect(await style(page.locator("body"), "background-color")).toBe(await token(page, "--fv-canvas"));
  expect(await style(page.locator("header h1"), "color")).toBe(await token(page, "--ink-strong"));
  await expect(page.getByRole("navigation", { name: "Apps" }).getByTestId("logo")).toBeVisible();
  const menu = page.locator("nav[data-collapsed]");
  expect(await font(menu.locator("p"))).toBe("Sora 17px 700");
  for (const item of await menu.locator("a[data-menu]:not(.btn)").all()) {
    expect((await box(item)).height).toBe(36);
    expect(await font(item)).toMatch(/^Inter 13.5px (500|600)$/);
  }
}

/** The Arabic name is there, written from the right, and nothing of it is cut off. */
async function arabic(at: Locator): Promise<void> {
  await expect(at.first()).toBeVisible();
  expect(await at.first().evaluate((el) => [getComputedStyle(el).direction, el.scrollWidth <= el.clientWidth || getComputedStyle(el).display === "inline"])).toEqual(["rtl", true]);
}

/** Every button in the page or the window; those in a row are 28px high, as in HRFlow. */
async function buttons(root: Locator): Promise<void> {
  const all = await root.locator(".btn").all();
  expect(all.length).toBeGreaterThan(0);
  for (const button of all) {
    const inRow = await button.evaluate((el) => el.classList.contains("btn-row"));
    expect(await font(button)).toBe(inRow ? "Inter 12.5px 600" : "Inter 13px 600");
    expect(await style(button, "border-radius")).toBe("8px");
    expect((await box(button)).height).toBe(inRow ? 28 : 32);
  }
}

async function table(root: Locator): Promise<void> {
  const heads = await root.locator("thead th").all();
  expect(heads.length).toBeGreaterThan(1);
  for (const head of heads) expect(await font(head)).toBe("Inter 12px 600");
  const cells = await root.locator("tbody td, tbody th").all();
  expect(cells.length).toBeGreaterThan(1);
  for (const cell of cells) expect(await font(cell)).toMatch(/^Inter 13.5px /);
  // The name in each row
  for (const row of await root.locator("tbody tr").all()) {
    expect(await font(row.getByText(/Example/).first())).toMatch(/^Inter 13.5px /);
  }
}

const card = async (at: Locator) => expect(await style(at, "border-radius")).toBe("14px");
const wholePage = async (page: Page) => {
  expect(await unlike(page)).toEqual([]);
  expect(await unreadable(page)).toEqual([]);
};

for (const theme of THEMES) {
  test.describe(`like HRFlow, ${theme}`, () => {
    test("the Clients page", async ({ page }) => {
      await open(page, theme, "/contracts/clients");
      const main = page.locator("main");
      await main.getByText(ARABIC).waitFor();
      await frame(page);
      await buttons(main);
      await table(main);
      await arabic(main.getByText(ARABIC));
      await card(main.locator("section"));
      // The top bar names the page; no second title repeats it. The search is as high as the button beside it.
      await expect(main.locator("h2")).toHaveCount(0);
      expect((await box(page.getByTestId("client-search"))).height).toBe(32);
      expect(await style(page.getByTestId("client-search"), "border-radius")).toBe("8px");
      const initials = main.locator("tbody .tile");
      expect(await style(initials, "border-radius", "width", "height")).toBe("9px | 32px | 32px");
      await wholePage(page);
    });

    test("a client page", async ({ page }) => {
      await open(page, theme, `/contracts/clients/${ID}`);
      const main = page.getByTestId("client-page");
      await main.getByText("East wing").first().waitFor();
      await frame(page);
      await buttons(main);
      await table(main.locator("section").first());
      await arabic(main.getByText(ARABIC));
      await arabic(main.getByText("د. منى المثال"));
      expect(await font(main.locator("h2 > bdi"))).toBe("Sora 17px 700");
      expect(await main.locator("section").count()).toBe(7);
      for (const section of await main.locator("section").all()) await card(section);
      for (const title of await main.locator("h3, h4").all()) expect(await font(title)).toBe("Sora 16px 700");
      expect(await font(main.locator("li > span").nth(1))).toMatch(/^Inter 13.5px /);
      await wholePage(page);
    });

    test("Supported products", async ({ page }) => {
      await open(page, theme, "/contracts/settings");
      const main = page.locator("main");
      await main.getByText("Example Worklist").waitFor();
      await frame(page);
      await buttons(main);
      await table(main);
      await card(main.locator(".card"));
      await wholePage(page);
    });

    test("Support Desk", async ({ page }) => {
      await open(page, theme, "/desk/");
      await frame(page);
      await wholePage(page);
    });

    test("the mouse, the keyboard and a switched-off button", async ({ page }) => {
      await open(page, theme, `/contracts/clients/${ID}`);
      const edit = page.getByRole("button", { name: "Edit details" });
      const plain = await style(edit, "background-color");
      await edit.hover();
      expect(await style(edit, "background-color")).not.toBe(plain);
      expect(await unreadable(page)).toEqual([]);
      await page.mouse.move(0, 0);
      await page.keyboard.press("Tab");
      await edit.focus();
      expect(await style(edit, "outline-style", "outline-width")).toBe("solid | 2px");
      await edit.evaluate((el: HTMLButtonElement) => { el.disabled = true; });
      await edit.hover({ force: true });
      expect(await style(edit, "background-color")).toBe(plain);
    });

    test("a window", async ({ page }) => {
      await open(page, theme, `/contracts/clients/${ID}`);
      await page.getByRole("button", { name: "Edit details" }).click();
      const window = page.getByRole("dialog");
      expect(await font(window.locator("h2"))).toBe("Sora 17px 700");
      await buttons(window);
      for (const field of await window.locator("input, textarea, button[role=combobox]").all()) {
        expect(await style(field, "border-radius")).toBe("8px");
        expect(await font(field)).toMatch(/^Inter 13.5px /);
        expect(await style(field, "border-top-color")).toBe(await token(page, "--field-outline"));
      }
      expect(await style(window.locator(".tile"), "border-radius")).toBe("11px");
      await wholePage(page);
    });
  });
}

test("the fonts are files of the app", async ({ page }) => {
  const fonts: string[] = [];
  page.on("response", (r) => { if (r.request().resourceType() === "font") fonts.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  await open(page, "light", "/contracts/clients");
  await page.evaluate(() => document.fonts.ready);
  expect(fonts.sort()).toEqual([expect.stringMatching(/^200 \/assets\/inter-latin-wght/), expect.stringMatching(/^200 \/assets\/sora-latin-wght/)]);
  expect(await (await page.request.get("/assets/licences/heart-pulse-icon.txt")).text()).toContain("https://creativecommons.org/licenses/by/4.0/");
  for (const font of ["inter", "sora"]) {
    expect(await (await page.request.get(`/assets/licences/${font}-font.txt`)).text()).toContain("SIL Open Font License, Version 1.1");
  }
});

test("the measurement sees a font that did not load, and a size of a screen's own", async ({ page }) => {
  await page.route("**/sora-latin-*.woff2", (r) => r.abort());
  await open(page, "light", "/contracts/clients");
  await page.locator("header h1").evaluate((el) => el.style.setProperty("font-size", "18px"));
  await page.locator("main .card, main section").first().evaluate((el) => el.style.setProperty("border-radius", "22px"));
  const found = (await unlike(page)).join("\n");
  expect(found).toContain("the font Sora did not load");
  expect(found).toContain("text of 18px");
  expect(found).toContain("corner of 22px");
});

test("the measurement sees a wrong window, a title in the wrong font or weight, text in the title font, and a broken font file", async ({ page }) => {
  await open(page, "light", `/contracts/clients/${ID}`);
  await page.getByTestId("client-page").locator("h2").evaluate((el) => el.style.setProperty("font", "400 17px Inter"));
  await page.locator("main p, main dd, main li span").first().evaluate((el) => el.style.setProperty("font-family", "Sora"));
  await page.evaluate(async () => {
    const broken = new FontFace("Inter", "url(/assets/not-there.woff2)", { weight: "900" });
    (document.fonts as unknown as Set<FontFace>).add(broken);
    await broken.load().catch(() => undefined);
  });
  const found = (await unlike(page)).join("\n");
  expect(found).toContain("title in Inter 400");
  expect(found).toContain("font Sora: ");
  expect(found).toContain("a file of the font Inter did not load");

  const title = page.getByTestId("client-page").locator("h2");
  await title.evaluate((el) => el.style.removeProperty("font"));
  expect((await unlike(page)).join("\n")).not.toContain("title in");
  await title.locator("bdi").first().evaluate((el) => el.style.setProperty("font", "400 17px Inter"));
  expect((await unlike(page)).join("\n")).toContain("words of a title in Inter 400");

  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByRole("dialog").evaluate((el) => el.style.setProperty("border-radius", "22px"));
  expect((await unlike(page)).join("\n")).toContain("corner of 22px: <dialog>");
});

/** Buttons, fields and menu rows that are lower than a finger needs. */
const tooLow = (page: Page) => page.evaluate(() => {
  const windows = document.querySelectorAll("dialog:modal");
  const root = windows[windows.length - 1] ?? document.body;
  return Array.from(root.querySelectorAll<HTMLElement>("button, a.btn, a[data-menu], select:not([aria-hidden]), textarea, input:not([type=checkbox], [type=radio])"))
    .filter((el) => el.checkVisibility() && !el.closest("[inert]") && el.getBoundingClientRect().height > 1 && el.getBoundingClientRect().height < 44)
    .map((el) => `${el.getBoundingClientRect().height}px: ${el.getAttribute("aria-label") ?? el.textContent?.trim() ?? ""}`);
});

for (const theme of THEMES) {
  test(`on a phone everything is large enough for a finger, and nothing is wider than the screen, ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const check = async () => {
      expect(await tooLow(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
      await wholePage(page);
    };
    for (const path of ["/contracts/clients", "/contracts/settings", `/contracts/clients/${ID}`]) {
      await open(page, theme, path);
      await page.locator("main .btn").first().waitFor();
      await check();
    }
    await page.getByRole("button", { name: "Edit details" }).click();
    await check();
    await page.keyboard.press("Escape");
    await page.getByTestId("account-button").click();
    await check();
    await page.keyboard.press("Escape");
    await page.getByTestId("burger").click();
    await check();
  });
}
