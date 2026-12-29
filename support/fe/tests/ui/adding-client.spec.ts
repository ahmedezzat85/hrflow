// Adding a client (CLI-3c) in a real browser: from the search box, in a form with its two optional fields, and with the
// "New client" button. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const NEW = "River Example Clinic";
const NUMBER = "0100 000 0099";
const PALM = { id: "00000000-0000-4000-8000-000000000001", name: "Palm Example Clinic", name_ar: null, city: "Giza",
  phone: "+20 100 000 0001", main_contact: null, archived: false };
const RIVAR = { id: "00000000-0000-4000-8000-000000000002", name: "Rivar Example Clinic", city: "Tanta" as string | null, archived: false };
const OLD = { id: "00000000-0000-4000-8000-000000000003", name: "River Example Centre", city: null as string | null, archived: true };

interface Contact { id: string; name: string; phone: string | null; version: number }
const saved = (id: string, name: string, phone: string | null = null) => ({
  id, name, name_ar: null, legal_name: null, tax_number: null, address: null, city: null as string | null, phone, note: null,
  archived_at: null as string | null, archived_by: null, added_at: "2027-01-05T09:00:00Z", added_by: "Mona Example", version: 1,
  sites: [{ id: `${id}-site`, name: "Main site", city: null, address: null, time_zone: "Africa/Cairo", note: null }],
  contacts: [] as (Contact & { job_title: null; email: null; is_main: boolean; site: null })[],
  products: [] as never[],
});
type Client = ReturnType<typeof saved>;
type Body = Record<string, string | number>;

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) }).catch(() => undefined);

/** An API that keeps what is added, answers a repeated id with the same client and checks the version. */
async function answer(page: Page, options: { permissions?: string[]; similar?: unknown[] } = {}) {
  const state = {
    clients: new Map<string, Client>(), adds: [] as Body[], details: [] as Body[], similarAsked: [] as Body[], urls: [] as string[],
    fail: 0, lose: false, // lose: saved, but the answer does not arrive
    wait: null as Promise<void> | null, waitSimilar: null as Promise<void> | null,
    only() { return [...this.clients.values()][0]!; },
    /** What another person does meanwhile. */
    other(change: Partial<Client>) { const c = this.only(); this.clients.set(c.id, { ...c, ...change, version: c.version + 1 }); },
  };
  page.on("request", (r) => state.urls.push(r.url()));
  const session = sessionFor("agent");
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? session.permissions }));
  const finish = (route: Route, client: Client) => {
    if (!state.lose) return json(route, client);
    state.lose = false;
    return route.abort();
  };
  await page.route("**/api/clients", async (route) => {
    const body = route.request().postDataJSON() as Body;
    state.adds.push(body);
    if (state.wait) await state.wait;
    if (state.fail) return json(route, { detail: "x" }, state.fail);
    const id = String(body.id);
    if (!state.clients.has(id)) state.clients.set(id, saved(id, String(body.name), String(body.phone) || null));
    return finish(route, state.clients.get(id)!);
  });
  await page.route("**/api/agreements/clients", (r) => json(r, { total: 0, rows: [] }));
  await page.route("**/api/clients/**", async (route) => {
    const [id = "", what] = new URL(route.request().url()).pathname.replace("/api/clients/", "").split("/");
    if (what === "opened") return route.fulfill({ status: 204 });
    const client = state.clients.get(id) ?? [PALM, RIVAR, OLD].filter((c) => c.id === id).map((c) => saved(c.id, c.name))[0];
    if (!client) return json(route, { detail: "not found" }, 404);
    if (what !== "first-contact") return json(route, client);
    const body = route.request().postDataJSON() as Body;
    state.details.push(body);
    if (state.wait) await state.wait;
    if (state.fail) return json(route, { detail: "x" }, state.fail);
    const contact = client.contacts.find((c) => c.id === body.contact_id);
    if (body.version !== client.version || body.contact_version !== (contact?.version ?? 0)) {
      return json(route, { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 2 }, 409);
    }
    const contacts = body.contact_name ? [{ id: String(body.contact_id), name: String(body.contact_name), job_title: null,
      phone: contact && contact.phone !== client.phone ? contact.phone : String(body.phone) || null, email: null, is_main: true, site: null, version: (contact?.version ?? 0) + 1 }] : [];
    const next = { ...client, phone: String(body.phone) || null, contacts, version: client.version + 1 };
    state.clients.set(id, next);
    return finish(route, next);
  });
  await page.route("**/api/clients/search", (route) => {
    const text = (route.request().postDataJSON() as { text: string }).text.toLowerCase();
    const clients = text && PALM.name.toLowerCase().includes(text) ? [PALM] : [];
    return json(route, { total: clients.length, clients, exact: text === PALM.name.toLowerCase() });
  });
  await page.route("**/api/clients/similar", async (route) => {
    state.similarAsked.push(route.request().postDataJSON() as Body);
    if (state.waitSimilar) await state.waitSimilar;
    return json(route, { clients: options.similar ?? [] });
  });
  await page.clock.setFixedTime("2027-01-05T10:00:00Z");
  return state;
}

function gate(): { wait: Promise<void>; open: () => void } {
  let open: () => void = () => undefined;
  return { wait: new Promise<void>((r) => (open = r)), open: () => open() };
}

const box = (page: Page) => page.getByTestId("client-search");
const addRow = (page: Page) => page.getByTestId("client-add");
const similar = (page: Page) => page.getByTestId("client-similar");
const highlighted = (page: Page) => page.locator("[role='option'][aria-selected='true']");
const picked = async (page: Page) => JSON.parse((await page.getByTestId("picked").textContent()) ?? "") as { client: string; site: string };
const input = (page: Page, name: string) => page.locator(`input[name="${name}"]`);
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function addInForm(page: Page): Promise<void> {
  await page.goto("/ui-test/picker");
  await box(page).fill(NEW);
  await expect(addRow(page)).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("added-details")).toBeVisible();
}

test.describe("Add as new in the search box", () => {
  test("from the keyboard alone, name to saved client, in Find a client", async ({ page }) => {
    const state = await answer(page);
    await page.goto("/desk/");
    await page.getByTestId("find-client").waitFor();
    await page.keyboard.press("c");
    await expect(box(page)).toBeFocused();
    await page.keyboard.type(NEW);
    await expect(highlighted(page)).toContainText(`Add “${NEW}” as new`);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 2 })).toHaveText(NEW);
    await expect(page.getByTestId("client-page")).toContainText("Added on 5 January 2027 by Mona Example");
    expect(state.adds).toEqual([{ id: expect.stringMatching(/^[0-9a-f-]{36}$/) as unknown, name: NEW, phone: "" }]);
    await expect(page).toHaveURL(new RegExp(`/desk/clients/${String(state.adds[0]!.id)}$`));
  });

  test("offered with two letters and no client of exactly that name, below the clients found", async ({ page }) => {
    await answer(page);
    await page.goto("/contracts/clients");
    const results = page.getByTestId("client-results");
    for (const [text, offered] of [["P", false], ["7 7", false], ["Palm", true], ["palm example clinic", false], ["ري", true]] as const) {
      await box(page).fill(text);
      await expect(results).toHaveAttribute("data-search", "searching");
      await expect(results).toHaveAttribute("data-search", "ready");
      await expect(addRow(page), text).toHaveCount(offered ? 1 : 0);
    }
    await box(page).fill("Palm");
    await expect(page.getByRole("option")).toHaveCount(2);
    await expect(highlighted(page)).toContainText("Palm Example Clinic");
    await page.keyboard.press("ArrowUp");
    await expect(highlighted(page)).toContainText("Add “Palm” as new");
  });

  test("pressing twice, and trying again after a lost answer, sends one id; another text gets a new one", async ({ page }) => {
    const state = await answer(page);
    const held = gate();
    state.wait = held.wait;
    state.lose = true;
    await page.goto("/contracts/clients");
    await box(page).fill(NEW);
    await expect(addRow(page)).toBeVisible();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Enter");
    await expect(addRow(page)).toContainText("Adding the client…");
    await page.keyboard.press("Escape"); // the answer is on its way: the text stays
    held.open();
    await expect(page.getByTestId("not-added")).toHaveText("Not added. Check your connection, then try again.");
    await expect(box(page)).toHaveValue(NEW);
    await expect(box(page)).toBeFocused();
    expect(state.adds).toHaveLength(1);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("client-page")).toBeVisible();
    expect(state.adds[1]).toEqual(state.adds[0]);
    expect(state.clients.size).toBe(1);

    await page.goto("/contracts/clients");
    state.fail = 500;
    for (const text of ["First Example", "Second Example"]) {
      await box(page).fill(text);
      await expect(page.getByTestId("not-added")).toHaveCount(0);
      await expect(highlighted(page)).toContainText(text);
      await page.keyboard.press("Enter");
      await expect(page.getByTestId("not-added")).toBeVisible();
    }
    expect(new Set(state.adds.map((a) => a.id)).size).toBe(3);
  });

  test("a similar client that comes late does not take the highlight; Enter still adds", async ({ page }) => {
    const state = await answer(page, { similar: [RIVAR, OLD] });
    const held = gate();
    state.waitSimilar = held.wait;
    await page.goto("/contracts/clients");
    await box(page).fill(NEW);
    await expect(highlighted(page)).toContainText("as new");
    const row = await box(page).getAttribute("aria-activedescendant");
    held.open();
    await expect(similar(page)).toHaveCount(2);
    await expect(similar(page).first()).toContainText("Similar: Rivar Example Clinic, Tanta");
    await expect(similar(page).first()).toContainText("Is it the same place?");
    await expect(similar(page).nth(1)).toContainText("Archived.");
    await expect(highlighted(page)).toContainText("as new");
    expect(await box(page).getAttribute("aria-activedescendant")).toBe(row);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { level: 2 })).toHaveText(NEW);
    expect(state.adds).toHaveLength(1);
  });

  test("Open this client: with the up arrow; a client already in the list is not repeated", async ({ page }) => {
    const state = await answer(page, { similar: [PALM, RIVAR] });
    await page.goto("/contracts/clients");
    await box(page).fill("Palm");
    await expect(similar(page)).toHaveCount(1);
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("ArrowUp");
    await expect(highlighted(page)).toContainText("Open this client");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/contracts/clients/${RIVAR.id}$`));
    expect(state.adds).toEqual([]);
  });

  test("without the permission: a note, no Add, no button and no question about similar clients", async ({ page }) => {
    const state = await answer(page, { permissions: ["contracts.client.read"], similar: [RIVAR] });
    await page.goto("/contracts/clients");
    for (const text of [NEW, NUMBER]) {
      await box(page).fill(text);
      await expect(page.getByTestId("cannot-add")).toHaveText("You cannot add clients. Ask your manager to add it.");
      await expect(page.getByRole("option")).toHaveCount(0);
      await page.keyboard.press("Enter");
    }
    await expect(page.getByTestId("new-client")).toHaveCount(0);
    expect([state.adds, state.similarAsked]).toEqual([[], []]);
  });
});

test.describe("adding in a form", () => {
  test("a number first, then the name; the client is chosen with its site and the number", async ({ page }) => {
    const state = await answer(page);
    await page.goto("/ui-test/picker");
    await box(page).fill(NUMBER);
    await expect(highlighted(page)).toContainText(`Add a client with ${NUMBER}`);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("combobox", { name: "Name of the new client" })).toHaveValue("");
    await expect(page.getByTestId("kept-phone")).toHaveText(`Phone of the new client: ${NUMBER}`);
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("kept-phone")).toHaveCount(0);
    await box(page).fill(NUMBER);
    await expect(addRow(page)).toBeVisible();
    await page.keyboard.press("Enter");
    await box(page).fill(NEW);
    await expect(highlighted(page)).toContainText(NEW);
    await page.keyboard.press("Enter");
    await expect(page.getByText("Saved. You can carry on.")).toBeVisible();
    await expect(page.getByText("Added", { exact: true })).toBeVisible();
    await expect(button(page, "Change")).toBeFocused();
    await expect(input(page, "phone")).toHaveValue(NUMBER);
    expect(state.adds[0]).toMatchObject({ name: NEW, phone: NUMBER });
    const { id } = state.only();
    expect(await picked(page)).toEqual({ client: id, site: `${id}-site` });
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("goes on");
    expect(state.details).toEqual([]); // nothing more to save
  });

  test("both fields are saved with one call, when the focus leaves them", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    await page.keyboard.press("Tab");
    await page.keyboard.type(NUMBER);
    await page.keyboard.press("Tab");
    await page.keyboard.type("Dr. Example");
    expect(state.details).toEqual([]);
    await page.keyboard.press("Tab");
    await expect(page.getByTestId("added-details")).toContainText("Saved");
    await expect(page.getByLabel("What is wrong?")).toBeFocused();
    expect(state.details).toHaveLength(1);
    expect(state.details[0]).toMatchObject({ version: 1, contact_version: 0, phone: NUMBER, contact_name: "Dr. Example" });
    await input(page, "contact_name").fill("Dr. Example Two");
    await page.keyboard.press("Enter");
    await expect.poll(() => state.only().contacts.map((c) => c.name)).toEqual(["Dr. Example Two"]);
    expect(state.details[1]).toMatchObject({ version: 2, contact_version: 1, contact_id: state.details[0]!.contact_id });
  });

  test("a failed save keeps the client and the text, leaves the focus, and the form waits", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.fail = 500;
    await input(page, "phone").fill(NUMBER);
    await page.getByLabel("What is wrong?").click();
    await expect(page.getByTestId("not-saved")).toContainText("Check your connection, then try again.");
    await expect(page.getByLabel("What is wrong?")).toBeFocused();
    await expect(input(page, "phone")).toHaveValue(NUMBER);
    expect((await picked(page)).client).toBe(state.only().id);
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("waits");
    state.fail = 0;
    await button(page, "Try again").click();
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
    await expect(input(page, "phone")).toBeFocused();
    expect(state.only().phone).toBe(NUMBER);
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("goes on");
  });

  test("someone else changed the client: nothing is overwritten until Save again", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.other({ phone: "+20 100 000 0055" });
    await input(page, "phone").fill(NUMBER);
    await input(page, "contact_name").fill("Dr. Example");
    await page.keyboard.press("Tab");
    const details = page.getByTestId("added-details");
    await expect(details).toContainText("Not saved. Someone else changed this");
    await expect(details).toContainText("Omar Example saved: +20 100 000 0055");
    await expect(input(page, "phone")).toHaveValue(NUMBER);
    await input(page, "phone").focus();
    await page.getByLabel("What is wrong?").click(); // leaving the fields again does not decide it
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("waits");
    expect(state.details).toHaveLength(1);
    await button(page, "Save again").click();
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
    expect(state.only()).toMatchObject({ phone: NUMBER, contacts: [{ name: "Dr. Example" }] });

    state.other({ phone: "+20 100 000 0066" });
    await input(page, "phone").fill("0100 000 0077");
    await page.keyboard.press("Enter");
    await button(page, "Discard my changes").click();
    await expect(input(page, "phone")).toHaveValue("+20 100 000 0066");
    await expect(input(page, "phone")).toBeFocused();
    expect(state.only().phone).toBe("+20 100 000 0066");
  });

  test("a lost answer is not shown as someone else's change; an archived client is said", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.lose = true;
    await input(page, "contact_name").fill("Dr. Example");
    await page.keyboard.press("Enter");
    await expect(button(page, "Try again")).toBeVisible();
    await button(page, "Try again").click();
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
    expect(state.only().contacts).toHaveLength(1);
    state.other({ archived_at: "2027-01-05T10:00:00Z" });
    await input(page, "phone").fill(NUMBER);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("not-saved")).toContainText("Someone archived this client meanwhile.");
    await expect(input(page, "phone")).toHaveValue(NUMBER);
  });

  for (const key of ["phone", "contact_name"] as const) {
    test(`the answer to a save was lost, then the field is cleared: the form waits until that is stored (${key})`, async ({ page }) => {
      const state = await answer(page);
      await addInForm(page);
      state.lose = true;
      await input(page, key).fill(NUMBER);
      await page.keyboard.press("Enter");
      await expect(button(page, "Try again")).toBeVisible();
      await input(page, key).fill("");
      await button(page, "Next").click();
      await expect(page.getByTestId("next")).toHaveText("waits");
      await button(page, "Save again").click();
      await expect(page.getByTestId("not-saved")).toHaveCount(0);
      expect(state.only()).toMatchObject({ phone: null, contacts: [] });
      await button(page, "Next").click();
      await expect(page.getByTestId("next")).toHaveText("goes on");
      const sent = state.details.length;
      await input(page, "phone").focus();
      await page.getByLabel("What is wrong?").click();
      await button(page, "Next").click();
      expect(state.details).toHaveLength(sent); // what is stored is known again: nothing more to ask
    });
  }

  test("a change made while the first save is on its way is saved after it", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    const held = gate();
    state.wait = held.wait;
    await input(page, "phone").fill(NUMBER);
    await page.keyboard.press("Enter");
    await expect.poll(() => state.details.length).toBe(1);
    await input(page, "contact_name").fill("Dr. Example");
    await button(page, "Next").click();
    held.open();
    await expect(page.getByTestId("next")).toHaveText("goes on");
    expect(state.details.map((d) => d.version)).toEqual([1, 2]);
    expect(state.only()).toMatchObject({ phone: NUMBER, contacts: [{ name: "Dr. Example" }] });
  });

  test("someone else gave the contact a number: the form names them, and a later change of the name keeps it", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    await input(page, "phone").fill(NUMBER);
    await input(page, "contact_name").fill("Dr. Example");
    await page.keyboard.press("Enter");
    await expect.poll(() => state.only().contacts.length).toBe(1);
    const now = state.only();
    state.clients.set(now.id, { ...now, contacts: now.contacts.map((c) => ({ ...c, name: "Dr. Example Omar", phone: "+20 100 000 0088", version: c.version + 1 })) });
    await input(page, "contact_name").fill("Dr. Example Two");
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("added-details")).toContainText("Omar Example saved: Dr. Example Omar");
    await button(page, "Discard my changes").click();
    await input(page, "contact_name").fill("Dr. Example Three");
    await page.keyboard.press("Enter");
    await expect.poll(() => state.only().contacts[0]).toMatchObject({ name: "Dr. Example Three", phone: "+20 100 000 0088" });
  });

  test("several people changed the client and archived the contact: no value is given to one of them", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    await input(page, "phone").fill(NUMBER);
    await input(page, "contact_name").fill("Dr. Example");
    await page.keyboard.press("Enter");
    await expect.poll(() => state.only().contacts.length).toBe(1);
    state.other({ phone: "+20 100 000 0055" });
    state.other({ city: "Giza" }); // the refusal names only the last one
    const now = state.only();
    state.clients.set(now.id, { ...now, contacts: [] }); // archiving a contact does not change the client's version
    await input(page, "phone").fill("0100 000 0077");
    await page.keyboard.press("Enter");
    const details = page.getByTestId("added-details");
    await expect(details).toContainText("Now saved: +20 100 000 0055");
    await expect(details).not.toContainText("Omar Example saved:");
  });

  test("two presses of Enter before a refused answer: the second is no answer to a conflict not seen yet", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.other({ phone: "+20 100 000 0055" });
    const held = gate();
    state.wait = held.wait;
    await input(page, "phone").fill(NUMBER);
    await page.keyboard.press("Enter");
    await page.keyboard.press("Enter");
    held.open();
    await expect(button(page, "Save again")).toBeVisible();
    await page.keyboard.press("Enter"); // in the field: still no answer
    await page.getByLabel("What is wrong?").click();
    await expect(page.getByTestId("added-details")).toContainText("Omar Example saved: +20 100 000 0055");
    expect(state.details).toHaveLength(1);
    expect(state.only().phone).toBe("+20 100 000 0055");
    await button(page, "Save again").dblclick();
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
    await expect.poll(() => state.only().phone).toBe(NUMBER);
    expect(state.details).toHaveLength(2);
  });

  test("the same field typed on while it is being saved: the last text is stored before the form goes on", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    const held = gate();
    state.wait = held.wait;
    await input(page, "contact_name").fill("Dr. One");
    await button(page, "Next").click();
    await expect.poll(() => state.details.length).toBe(1);
    await input(page, "contact_name").fill("Dr. Two");
    held.open();
    await expect(page.getByTestId("next")).toHaveText("goes on");
    await expect(input(page, "contact_name")).toHaveValue("Dr. Two");
    expect(state.only().contacts.map((c) => c.name)).toEqual(["Dr. Two"]);
    await expect(page.getByTestId("added-details")).toContainText("Saved");
    await input(page, "contact_name").fill("Dr. Three");
    await expect(page.getByTestId("added-details")).not.toContainText("Saved");
  });

  test("archived meanwhile with the same text stored: not saved, the form waits, and Change is possible", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.other({ phone: NUMBER, archived_at: "2027-01-05T10:00:00Z" });
    await input(page, "phone").fill(NUMBER);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("not-saved")).toContainText("Someone archived this client meanwhile.");
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("waits");
    state.other({ archived_at: null }); // restored on its page
    await button(page, "Try again").click();
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("goes on");
    state.other({ archived_at: "2027-01-05T10:00:00Z" });
    await input(page, "phone").fill("0100 000 0077");
    await button(page, "Change").click();
    await button(page, "Change without saving").click();
    await expect(box(page)).toBeFocused();
    expect(await picked(page)).toEqual({ client: null, site: null });
  });

  test("an archived client is never chosen: a repeated Add, and one archived after it was found", async ({ page }) => {
    const state = await answer(page);
    await page.goto("/ui-test/picker");
    state.lose = true;
    await box(page).fill(NEW);
    await expect(addRow(page)).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("not-added")).toBeVisible();
    state.other({ archived_at: "2027-01-05T10:00:00Z" });
    await page.keyboard.press("Enter");
    await expect(page.getByRole("alert").filter({ hasText: "is archived" })).toBeVisible();
    expect(await picked(page)).toEqual({ client: null, site: null });
    state.clients.set(PALM.id, { ...saved(PALM.id, PALM.name), archived_at: "2027-01-05T10:00:00Z" });
    await box(page).fill("Palm");
    await expect(highlighted(page)).toContainText(PALM.name);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("alert").filter({ hasText: `${PALM.name} is archived` })).toBeVisible();
    expect(await picked(page)).toEqual({ client: null, site: null });
  });

  test("Change saves what is typed first; when that fails, the text and the reason stay until the person decides", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    state.fail = 500;
    await input(page, "phone").fill(NUMBER);
    await button(page, "Change").click();
    await expect(page.getByTestId("change-unsaved")).toContainText("is not saved");
    await expect(page.getByTestId("not-saved")).toContainText("Check your connection");
    await expect(input(page, "phone")).toHaveValue(NUMBER);
    state.fail = 0;
    await button(page, "Change").click();
    await expect(box(page)).toBeFocused();
    expect(state.only().phone).toBe(NUMBER);
  });

  for (const way of ["click", "keyboard", "no focus on buttons"]) {
    test(`Change without saving, straight from the field, saves nothing: ${way}`, async ({ page }) => {
      const state = await answer(page);
      await addInForm(page);
      state.fail = 500;
      await input(page, "phone").fill(NUMBER);
      await button(page, "Change").click();
      const discard = button(page, "Change without saving");
      await expect(discard).toBeVisible();
      state.fail = 0; // the server is back
      const before = state.details.length;
      await input(page, "phone").fill("0100 000 0077");
      if (way === "keyboard") {
        while (!(await discard.evaluate((b) => b === document.activeElement))) await page.keyboard.press("Tab");
        await page.keyboard.press("Enter");
      } else {
        // Safari: a pressed button takes no focus, so the field does not know where the focus goes.
        if (way !== "click") await discard.evaluate((b) => b.removeAttribute("data-discards"));
        await discard.click();
      }
      await expect(box(page)).toBeFocused();
      await page.waitForTimeout(300);
      expect(state.details).toHaveLength(before);
      expect(state.only().phone).toBeNull();
      expect(await picked(page)).toEqual({ client: null, site: null });
    });
  }

  test("while sign-in is unavailable nothing is sent, the text stays, and it is saved afterwards", async ({ page }) => {
    const state = await answer(page);
    await addInForm(page);
    let down = true;
    await page.route("**/api/session", (r) => (down ? json(r, { detail: "sign-in unavailable" }, 503) : r.fallback()));
    await page.route("**/first-contact", (r) => (down ? json(r, { detail: "sign-in unavailable" }, 503) : r.fallback()));
    await input(page, "phone").fill(NUMBER);
    await page.keyboard.press("Enter"); // this one finds out
    await expect(page.getByTestId("not-saved")).toBeVisible();
    await expect(button(page, "Try again").last()).toBeVisible();
    let sent = 0;
    page.on("request", (r) => (sent += Number(r.url().endsWith("/first-contact"))));
    await input(page, "contact_name").fill("Dr. Example");
    await page.keyboard.press("Enter");
    await page.getByLabel("What is wrong?").click();
    await button(page, "Next").click();
    await expect(page.getByTestId("next")).toHaveText("waits");
    expect(sent).toBe(0);
    await expect(input(page, "contact_name")).toHaveValue("Dr. Example");
    down = false;
    await page.clock.runFor(31_000);
    await expect.poll(() => state.only().contacts.map((c) => c.name)).toEqual(["Dr. Example"]);
    expect(state.only().phone).toBe(NUMBER);
    await expect(page.getByTestId("not-saved")).toHaveCount(0);
  });

  test("an archived similar client is not chosen; an active one is", async ({ page }) => {
    await answer(page, { similar: [RIVAR, OLD] });
    await page.goto("/ui-test/picker");
    await box(page).fill(NEW);
    await similar(page).nth(1).click();
    await expect(page.getByRole("alert")).toHaveText("River Example Centre is archived. Restore it on its page first.");
    expect(await picked(page)).toEqual({ client: null, site: null });
    await similar(page).first().click();
    await expect.poll(() => picked(page)).toEqual({ client: RIVAR.id, site: `${RIVAR.id}-site` });
    await expect(page.getByTestId("added-details")).toHaveCount(0);
  });
});

test.describe("the New client button", () => {
  test("only the name; a failure keeps it; then the client page opens", async ({ page }) => {
    const state = await answer(page);
    await page.goto("/contracts/clients");
    await page.getByTestId("new-client").click();
    const dialog = page.getByRole("dialog", { name: "New client" });
    await expect(input(page, "name")).toBeFocused();
    await page.keyboard.press("Enter");
    expect(state.adds).toEqual([]); // empty
    await page.keyboard.type(NEW);
    state.fail = 500;
    await page.keyboard.press("Enter");
    await expect(dialog.getByTestId("not-saved")).toContainText("Not added");
    await expect(input(page, "name")).toHaveValue(NEW);
    state.fail = 0;
    await button(page, "Add client").click();
    await expect(page.getByTestId("client-page")).toContainText(NEW);
    expect(state.adds[1]).toEqual(state.adds[0]);
  });

  test("Is it one of these? opens the client instead; closing while saving opens nothing", async ({ page }) => {
    const state = await answer(page, { similar: [RIVAR, OLD] });
    await page.goto("/contracts/clients");
    await page.getByTestId("new-client").click();
    await page.keyboard.type(NEW);
    await expect(page.getByText("Is it one of these?")).toBeVisible();
    await expect.poll(() => state.similarAsked.at(-1)).toMatchObject({ name: NEW }); // a pause while typing asks about half a name
    await expect(page.getByTestId("one-of-these")).toContainText("Archived");
    const held = gate();
    state.wait = held.wait;
    await button(page, "Add client").click();
    await expect.poll(() => state.adds.length).toBe(1);
    await page.keyboard.press("Escape");
    held.open();
    await page.waitForTimeout(300);
    await expect(page).toHaveURL(/\/contracts\/clients$/);
    await page.getByTestId("new-client").click();
    await expect(input(page, "name")).toHaveValue("");
    await page.keyboard.type(NEW);
    await page.getByTestId("one-of-these").getByRole("button", { name: "Rivar" }).click();
    await expect(page).toHaveURL(new RegExp(`/contracts/clients/${RIVAR.id}$`));
  });
});

test("nothing typed is in an address or in storage", async ({ page }) => {
  const state = await answer(page);
  await addInForm(page);
  await input(page, "phone").fill(NUMBER);
  await input(page, "contact_name").fill("Dr. Example");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("added-details")).toContainText("Saved");
  const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, history.state]));
  for (const text of [...state.urls, kept]) expect(decodeURIComponent(text)).not.toMatch(/River|0099|Dr\./);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        const state = await answer(page, { similar: [RIVAR, OLD] });
        const problems: Record<string, string[]> = {};
        const check = async (name: string) => {
          expect(await page.evaluate(() => document.documentElement.scrollWidth), name).toBeLessThanOrEqual(width);
          problems[name] = await unreadable(page);
          if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/c3-${name.replaceAll(" ", "-")}-${theme}-${width}.png` });
        };
        await page.goto("/contracts/clients");
        await page.getByTestId("new-client").click();
        await page.keyboard.type(NEW);
        await expect(page.getByText("Is it one of these?")).toBeVisible();
        await check("new client");
        await page.goto("/ui-test/picker");
        await box(page).fill(NEW);
        await expect(similar(page)).toHaveCount(2);
        await check("similar");
        await page.keyboard.press("ArrowUp");
        await check("similar highlighted");
        await page.keyboard.press("ArrowDown");
        state.fail = 500;
        await page.keyboard.press("Enter");
        await expect(page.getByTestId("not-added")).toBeVisible();
        await check("not added");
        state.fail = 0;
        await page.keyboard.press("Enter");
        await expect(page.getByTestId("added-details")).toBeVisible();
        await check("added");
        state.other({ phone: "+20 100 000 0055" });
        await input(page, "phone").fill(NUMBER);
        await page.keyboard.press("Enter");
        await expect(button(page, "Save again")).toBeVisible();
        await check("conflict");
        await page.goto(`/contracts/clients/${state.only().id}`);
        await expect(page.getByTestId("client-page")).toBeVisible();
        await check("client page");
        await page.unroute("**/api/session");
        await page.route("**/api/session", (r) => json(r, sessionFor("viewer")));
        await page.goto("/contracts/clients");
        await box(page).fill(NEW);
        await expect(page.getByTestId("cannot-add")).toBeVisible();
        await check("cannot add");
        expect(problems).toEqual(Object.fromEntries(Object.keys(problems).map((name) => [name, []])));
      });
    }
  }
});
