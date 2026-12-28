// Adding, editing and archiving sites and contacts, and the main contact (CLI-2) in a real browser. The API is answered
// here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const site = (id: string, name: string, extra = {}) => ({ id, name, city: "Giza" as string | null, address: null as string | null,
  time_zone: "Africa/Cairo", note: null as string | null, version: 1, ...extra });
const contact = (id: string, name: string, extra = {}) => ({ id, name, job_title: null as string | null,
  phone: "+20 100 000 0009" as string | null, email: null as string | null, is_main: false, site_id: null as string | null,
  site: null as string | null, version: 1, ...extra });
const ONE = {
  id: ID, name: "Olive Example Clinic", name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza",
  phone: "+20 100 000 0001", note: null, archived_at: null as string | null, archived_by: null as string | null,
  added_at: "2027-01-04T08:12:00Z", added_by: "Omar Example", version: 4, sites: [site("s1", "Main site")],
  contacts: [contact("c1", "Dr. Mona Example", { is_main: true }), contact("c2", "Eng. Tarek Example")],
  products: [] as never[],
};
const TWO = { sites: [site("s1", "Main site"), site("s2", "East wing", { note: "Use the side door", version: 3 })] };
type Client = typeof ONE;
type Call = { what: string; body: Record<string, unknown> };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const gate = () => {
  let open = () => {};
  const wait = new Promise<void>((done) => (open = done));
  return { wait, open };
};

/** An API that checks the versions and the main contact, as the real one does. */
async function answer(page: Page, options: { client?: Partial<Client>; permissions?: string[] } = {}) {
  const state = {
    client: structuredClone({ ...ONE, ...options.client }) as Client,
    calls: [] as Call[], urls: [] as string[], refuse: null as { status: number; detail: string } | null, zones: true,
    /** Holds back the answer, not the change. */
    wait: null as Promise<void> | null,
    /** The change is stored, but its answer is lost. */
    lose: false,
    reads: 0, readFails: false,
    /** What another person does before the next change arrives. */
    first(list: "sites" | "contacts", id: string, change: Record<string, unknown>) {
      const record = this.client[list].find((one) => one.id === id)!;
      Object.assign(record, change, { version: record.version + 1 });
    },
  };
  const session = sessionFor("agent");
  page.on("request", (r) => state.urls.push(r.url()));
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? [...session.permissions, "contracts.client.write"] }));
  await page.route("**/api/time-zones", (r) => (state.zones
    ? json(r, [{ id: "Africa/Cairo", offset_minutes: 120 }, { id: "America/St_Johns", offset_minutes: -210 }, { id: "Asia/Riyadh", offset_minutes: 180 }])
    : json(r, { detail: "x" }, 500)));
  await page.route(`**/api/clients/${ID}**`, async (route) => {
    const request = route.request();
    const [list, id, action] = new URL(request.url()).pathname.replace(`/api/clients/${ID}`, "").slice(1).split("/") as ["sites" | "contacts", string?, string?];
    if (request.method() === "GET") {
      state.reads += 1;
      return state.readFails ? json(route, { detail: "x" }, 500) : json(route, state.client);
    }
    if ((list as string) === "opened") return route.fulfill({ status: 204 });
    const body = request.postDataJSON() as Record<string, unknown>;
    state.calls.push({ what: [request.method(), list, id, action].filter(Boolean).join(" "), body });
    if (state.refuse) return json(route, { detail: state.refuse.detail }, state.refuse.status);
    const conflict = () => json(route, { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 20 }, 409);
    if (state.client.archived_at) return conflict();
    const records = state.client[list] as ReturnType<typeof contact>[];
    const { version, make_main, main_seen, id: made, ...typed } = body;
    const fields = Object.fromEntries(Object.entries(typed).map(([key, value]) => [key, value === "" ? null : value]));
    const main = state.client.contacts.find((one) => one.is_main);
    if (!id) {
      const before = records.find((one) => one.id === made);
      if (before && Object.entries(fields).some(([key, value]) => before[key as "name"] !== value)) return conflict();
      if (!before) {
        records.push({ ...(list === "sites" ? site(String(made), "") : contact(String(made), "", { is_main: !main })), ...fields } as never);
      }
    } else {
      const record = records.find((one) => one.id === id);
      if (!record || record.version !== version) return conflict();
      if ((make_main || action === "main") && (main?.id ?? null) !== main_seen) return conflict();
      if (action === "archive") records.splice(records.indexOf(record), 1);
      else {
        if (make_main || action === "main") {
          if (main) Object.assign(main, { is_main: false, version: main.version + 1 });
          record.is_main = true;
        }
        Object.assign(record, fields, { version: record.version + 1 });
      }
    }
    for (const one of state.client.contacts) one.site = state.client.sites.find((s) => s.id === one.site_id)?.name ?? one.site;
    state.client.sites.sort((a, b) => a.name.localeCompare(b.name)); // as the real one
    const now = structuredClone(state.client);
    if (state.wait) await state.wait;
    if (state.lose) return route.abort();
    return json(route, now);
  });
  await page.clock.setFixedTime("2027-01-05T10:00:00Z");
  return state;
}

const open = async (page: Page, app = "contracts") => {
  await page.goto(`/${app}/clients/${ID}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
};
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const dialog = (page: Page) => page.getByRole("dialog");
const field = (page: Page, name: string) => dialog(page).locator(`[name="${name}"]`);
const said = (page: Page) => page.getByTestId("client-said");
const part = (page: Page, name: "Sites" | "Contacts") => page.getByRole("region", { name });
const send = (page: Page, name: string) => dialog(page).getByRole("button", { name, exact: true }).click();

test.describe("sites", () => {
  test("from the keyboard alone: the second site brings the list of sites, and the text says so", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await expect(part(page, "Sites")).toHaveCount(0);
    await button(page, "Add a site").focus();
    await page.keyboard.press("Enter");
    await expect(field(page, "name")).toBeFocused();
    await expect(dialog(page)).toContainText("The first one is called “Main site”.");
    await expect(field(page, "time_zone").locator("option:checked")).toHaveText("Cairo (UTC+02:00)");
    await expect(field(page, "time_zone").locator("option")).toHaveText(["Cairo (UTC+02:00)", "Riyadh (UTC+03:00)", "St Johns (UTC-03:30)"]);
    await page.keyboard.type("Canal road branch");
    await page.keyboard.press("Enter");
    await expect(dialog(page)).toHaveCount(0);
    await expect(said(page)).toContainText("Canal road branch was added");
    await expect(said(page)).toContainText("This client now has two sites");
    await expect(part(page, "Sites").getByRole("listitem")).toHaveCount(2);
    await expect(button(page, "Add a site")).toBeFocused();
    expect(state.calls).toEqual([{ what: "POST sites", body: { id: expect.stringMatching(/^[0-9a-f-]{36}$/), name: "Canal road branch",
      city: "", address: "", time_zone: "Africa/Cairo", note: "" } }]);
    expect(state.urls.join(" ")).not.toMatch(/canal/i);
  });

  test("the first site is named also when the new one comes before it in the list; the time zone starts as Cairo", async ({ page }) => {
    await answer(page, { client: { sites: [site("s1", "Main site", { time_zone: "Asia/Riyadh" })] } });
    await open(page);
    await button(page, "Add a site").click();
    await expect(field(page, "time_zone")).toHaveValue("Africa/Cairo");
    await field(page, "name").fill("Canal branch");
    await send(page, "Add site");
    await expect(said(page)).toContainText("The first one is “Main site”.");
  });

  test("edit: every field goes with the version of the site", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    await open(page, "desk");
    await button(page, "Edit East wing").click();
    await field(page, "city").fill("Mansoura");
    await field(page, "time_zone").selectOption("Asia/Riyadh");
    await send(page, "Save");
    await expect(said(page)).toHaveText("East wing was saved");
    await expect(part(page, "Sites").getByRole("listitem").filter({ hasText: "East wing" })).toContainText("Riyadh");
    expect(state.calls).toEqual([{ what: "PUT sites s2", body: { version: 3, name: "East wing", city: "Mansoura", address: "",
      time_zone: "Asia/Riyadh", note: "Use the side door" } }]);
  });

  test("a time zone that is not in the list stays, also when the list does not load", async ({ page }) => {
    const state = await answer(page, { client: { sites: [site("s1", "Main site"), site("s2", "Old wing", { time_zone: "Africa/Old_Town" })] } });
    state.zones = false;
    await open(page);
    await button(page, "Edit Old wing").click();
    await expect(dialog(page)).toContainText("The other time zones did not load.");
    await expect(field(page, "time_zone")).toHaveValue("Africa/Old_Town");
    await send(page, "Cancel");
    state.zones = true;
    await button(page, "Edit Old wing").click();
    await expect(field(page, "time_zone").locator("option")).toHaveCount(4);
    await expect(field(page, "time_zone")).toHaveValue("Africa/Old_Town");
    await expect(dialog(page)).not.toContainText("did not load");
  });

  test("archive: asks first; with one site left the list goes, and the focus is not lost", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    await open(page);
    await button(page, "Archive East wing").click();
    await expect(dialog(page)).toContainText("Archive East wing?");
    await expect(dialog(page)).toContainText("Old records keep the site name.");
    await expect(dialog(page)).not.toContainText("product");
    await send(page, "Archive site");
    await expect(said(page)).toHaveText("East wing was archived");
    await expect(part(page, "Sites")).toHaveCount(0);
    await expect(button(page, "Add a site")).toBeFocused();
    expect(state.calls).toEqual([{ what: "POST sites s2 archive", body: { version: 3 } }]);
  });
});

test.describe("contacts", () => {
  for (const [what, id, change, name, text] of [
    ["sites", "s2", { name: "West wing" }, "East wing", "West wing"],
    ["contacts", "c2", { name: "Eng. New Example", is_main: true }, "Eng. Tarek Example", "Eng. New Example"],
  ] as const) {
    test(`archive ${what}: changed while the question was open, so it is asked again with the new name`, async ({ page }) => {
      const state = await answer(page, { client: { ...TWO, contacts: [contact("c2", "Eng. Tarek Example")] } });
      await open(page);
      await button(page, `Archive ${name}`).click();
      state.first(what, id, change);
      await dialog(page).getByRole("button", { name: /^Archive/ }).dblclick();
      await expect(dialog(page)).toHaveCount(0);
      await expect(page.getByRole("alert")).toContainText("Someone else changed this client meanwhile.");
      await expect(page.getByRole("alert")).toBeFocused();
      expect(state.calls).toHaveLength(1);
      expect(state.client[what].some((one) => one.id === id)).toBe(true);
      await button(page, `Archive ${text}`).click();
      await expect(page.getByRole("alert")).toHaveCount(0);
      await expect(dialog(page)).toContainText(`Archive ${text}?`);
      if (what === "contacts") await expect(dialog(page)).toContainText("There is no main contact until you choose one.");
      await dialog(page).getByRole("button", { name: /^Archive/ }).click();
      await expect(said(page)).toHaveText(`${text} was archived`);
      expect(state.calls[1]!.body).toEqual({ version: state.calls[0]!.body.version as number + 1 });
    });
  }

  test("archive: only the version in the question is sent, also when the page has a newer one by then", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    const held = gate();
    state.wait = held.wait;
    await button(page, "Edit Eng. Tarek Example").click();
    await field(page, "name").fill("Eng. Renamed Example");
    await send(page, "Save");
    await expect.poll(() => state.calls.length).toBe(1);
    await page.keyboard.press("Escape");
    await button(page, "Archive Eng. Tarek Example").click();
    held.open();
    await expect(part(page, "Contacts")).toContainText("Eng. Renamed Example");
    await expect(dialog(page)).toContainText("Archive Eng. Tarek Example?");
    await send(page, "Archive contact");
    await expect(dialog(page)).toHaveCount(0);
    expect(state.calls[1]!.body).toEqual({ version: 1 });
    expect(state.client.contacts).toHaveLength(2);
  });

  test("add: name and phone are needed; without another site no site is asked", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Add contact").click();
    await expect(field(page, "site_id")).toHaveCount(0);
    await expect(field(page, "main")).toHaveCount(0);
    await field(page, "name").fill("Ms. Hoda Example");
    await send(page, "Add contact");
    await expect(field(page, "phone")).toBeFocused();
    expect(state.calls).toHaveLength(0);
    await field(page, "phone").fill("+20 100 000 0044");
    await send(page, "Add contact");
    await expect(said(page)).toHaveText("Ms. Hoda Example was added");
    await expect(part(page, "Contacts").getByRole("listitem")).toHaveCount(3);
    expect(state.calls[0]).toEqual({ what: "POST contacts", body: { id: expect.any(String), name: "Ms. Hoda Example",
      phone: "+20 100 000 0044", job_title: "", email: "", site_id: "" } });
    expect(state.urls.join(" ")).not.toMatch(/hoda|0044/i);
  });

  test("edit with a site and the main contact; a site that was archived stays until another is chosen", async ({ page }) => {
    const state = await answer(page, { client: { ...TWO, contacts: [ONE.contacts[0]!, contact("c2", "Eng. Tarek Example", { site_id: "old", site: "Old wing" })] } });
    await open(page);
    await button(page, "Edit Eng. Tarek Example").click();
    await expect(field(page, "site_id").locator("option:checked")).toHaveText("Old wing (archived)");
    await field(page, "site_id").selectOption({ label: "East wing" });
    await expect(dialog(page)).toContainText("Dr. Mona Example stops being the main contact.");
    await field(page, "main").check();
    await send(page, "Save");
    await expect(part(page, "Contacts").getByRole("listitem").nth(1)).toContainText("Main contact");
    expect(state.calls[0]!.body).toMatchObject({ version: 1, site_id: "s2", make_main: true, main_seen: "c1" });
    await button(page, "Edit Eng. Tarek Example").click();
    await expect(field(page, "main")).toHaveCount(0);
    await field(page, "email").fill("tarek@example.com");
    await send(page, "Save");
    await expect(dialog(page)).toHaveCount(0);
    expect(state.calls[1]!.body).toMatchObject({ make_main: false, main_seen: "c2" });
  });

  test("make main contact, then Undo", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Make main contact: Eng. Tarek Example").click();
    await expect(said(page)).toContainText("Eng. Tarek Example is now the main contact");
    await expect(button(page, "Edit Eng. Tarek Example")).toBeFocused();
    await button(page, "Undo").click();
    await expect(said(page)).toContainText("Dr. Mona Example is now the main contact");
    await expect(part(page, "Contacts").getByText("Main contact", { exact: true })).toHaveCount(1);
    expect(state.calls).toEqual([
      { what: "POST contacts c2 main", body: { version: 1, main_seen: "c1" } },
      { what: "POST contacts c1 main", body: { version: 2, main_seen: "c2" } },
    ]);
  });

  test("the mark moved meanwhile: nothing is undone, the page shows it and the person decides again", async ({ page }) => {
    const state = await answer(page, { client: { contacts: [...ONE.contacts, contact("c3", "Ms. Hoda Example")] } });
    await open(page);
    state.first("contacts", "c1", { is_main: false });
    state.first("contacts", "c3", { is_main: true });
    await button(page, "Make main contact: Eng. Tarek Example").click();
    await expect(page.getByRole("alert")).toContainText("Someone else changed this client meanwhile.");
    await expect(part(page, "Contacts").getByRole("listitem").nth(2)).toContainText("Main contact");
    await expect(said(page)).toHaveText("");
    await button(page, "Make main contact: Eng. Tarek Example").click();
    await expect(said(page)).toContainText("Eng. Tarek Example is now the main contact");
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(state.calls[1]!.body).toEqual({ version: 1, main_seen: "c3" });
  });

  test("archive the main contact: the question says that there is none then, and no Undo is offered for the next", async ({ page }) => {
    await answer(page);
    await open(page);
    await button(page, "Archive Dr. Mona Example").click();
    await expect(dialog(page)).toContainText("There is no main contact until you choose one.");
    await send(page, "Archive contact");
    await expect(said(page)).toHaveText("Dr. Mona Example was archived");
    await expect(button(page, "Add contact")).toBeFocused();
    await button(page, "Make main contact: Eng. Tarek Example").click();
    await expect(said(page)).toHaveText("Eng. Tarek Example is now the main contact");
  });
});

test.describe("saving", () => {
  test("someone else was first: their value is marked, the typed text stays, and Save again uses the new version", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    await open(page);
    await button(page, "Edit East wing").click();
    await field(page, "city").fill("Mansoura");
    state.first("sites", "s2", { city: "Mansoura East", time_zone: "Asia/Riyadh" });
    await send(page, "Save");
    await expect(page.getByRole("alert")).toContainText("Omar Example saved this 20 minutes ago.");
    await expect(field(page, "city")).toHaveValue("Mansoura");
    await expect(field(page, "time_zone")).toHaveValue("Asia/Riyadh");
    await expect(dialog(page).locator("[data-saved-value]")).toHaveText(["Omar Example saved: Mansoura East", "Omar Example saved: Riyadh (UTC+03:00)"]);
    await send(page, "Save again");
    await expect(said(page)).toContainText("Your text replaced what Omar Example saved.");
    expect(state.calls[1]!.body).toMatchObject({ version: 4, city: "Mansoura", time_zone: "Asia/Riyadh" });
  });

  test("Discard my changes keeps what they saved", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit Eng. Tarek Example").click();
    await field(page, "phone").fill("+20 100 000 0077");
    state.first("contacts", "c2", { phone: "+20 100 000 0090" });
    await send(page, "Save");
    await send(page, "Discard my changes");
    await expect(part(page, "Contacts")).toContainText("+20 100 000 0090");
    expect(state.calls).toHaveLength(1);
  });

  test("the main contact moved while the form was open: it names the new one before it is replaced", async ({ page }) => {
    const state = await answer(page, { client: { contacts: [...ONE.contacts, contact("c3", "Ms. Hoda Example")] } });
    await open(page);
    await button(page, "Edit Eng. Tarek Example").click();
    await field(page, "main").check();
    state.first("contacts", "c1", { is_main: false });
    state.first("contacts", "c3", { is_main: true });
    await send(page, "Save");
    await expect(dialog(page)).toContainText("Ms. Hoda Example stops being the main contact.");
    await expect(field(page, "main")).toBeChecked();
    await send(page, "Save again");
    await expect(said(page)).toHaveText("Eng. Tarek Example was saved");
    expect(state.calls[1]!.body).toMatchObject({ make_main: true, main_seen: "c3" });
  });

  test("archived meanwhile: the text can be copied and nothing more is sent", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    await open(page);
    await button(page, "Edit East wing").click();
    await field(page, "city").fill("Mansoura");
    state.client.sites.pop();
    await send(page, "Save");
    await expect(page.getByRole("alert")).toContainText("Someone archived this site meanwhile.");
    await expect(field(page, "city")).toHaveValue("Mansoura");
    await expect(dialog(page).getByRole("button", { name: "Save", exact: true })).toBeDisabled();
    await field(page, "city").press("Enter");
    expect(state.calls).toHaveLength(1);
  });

  test("the answer to Add was lost: the same id goes again, and text typed since then changes that contact", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Add contact").click();
    await field(page, "name").fill("Ms. Hoda Example");
    await field(page, "phone").fill("+20 100 000 0044");
    state.lose = true;
    await send(page, "Add contact");
    await expect(page.getByRole("alert")).toContainText("Check your connection");
    state.lose = false;
    await field(page, "phone").fill("+20 100 000 0055");
    await send(page, "Add contact");
    await expect(page.getByRole("alert")).toContainText("Not saved. Someone else changed this");
    await send(page, "Save again");
    await expect(part(page, "Contacts").getByRole("listitem")).toHaveCount(3);
    await expect(part(page, "Contacts")).toContainText("+20 100 000 0055");
    expect(state.calls.map((call) => call.what)).toEqual(["POST contacts", "POST contacts", `PUT contacts ${String(state.calls[0]!.body.id)}`]);
    expect(state.calls[1]!.body.id).toBe(state.calls[0]!.body.id);
  });

  for (const [what, add, first, cleared] of [
    ["sites", "Add a site", { name: "East wing", city: "Tanta" }, "city"],
    ["contacts", "Add contact", { name: "Ms. Hoda Example", phone: "+20 100 000 0044", email: "hoda@example.com" }, "email"],
  ] as const) {
    test(`the answer to Add was lost, then a field is cleared: it stays cleared (${what})`, async ({ page }) => {
      const state = await answer(page);
      await open(page);
      await button(page, add).click();
      for (const [name, value] of Object.entries(first)) await field(page, name).fill(value);
      state.lose = true;
      await dialog(page).getByRole("button", { name: /^Add/ }).click();
      await expect(page.getByRole("alert")).toContainText("Check your connection");
      state.lose = false;
      await field(page, cleared).fill("");
      await dialog(page).getByRole("button", { name: /^Add/ }).click();
      await expect(button(page, "Save again")).toBeVisible();
      await expect(field(page, cleared)).toHaveValue("");
      await send(page, "Save again");
      await expect(dialog(page)).toHaveCount(0);
      expect(state.calls.map((call) => call.body[cleared])).toEqual([first[cleared as keyof typeof first], "", ""]);
    });
  }

  test("the answer to a change was lost, then a field is set back: it stays as the person left it", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    await open(page);
    await button(page, "Edit East wing").click();
    await field(page, "city").fill("Tanta");
    state.lose = true;
    await send(page, "Save");
    await expect(page.getByRole("alert")).toContainText("Check your connection");
    state.lose = false;
    await field(page, "city").fill("Giza");
    await send(page, "Save");
    await expect(button(page, "Save again")).toBeVisible();
    await expect(field(page, "city")).toHaveValue("Giza");
    await send(page, "Save again");
    await expect.poll(() => state.client.sites[1]!.city).toBe("Giza");
  });

  test("a double press adds one; the next Add has a new id", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    let go = () => {};
    state.wait = new Promise((done) => (go = done));
    await button(page, "Add a site").click();
    await field(page, "name").fill("East wing");
    await dialog(page).getByRole("button", { name: "Add site", exact: true }).dblclick();
    await expect.poll(() => state.calls.length).toBe(1);
    go();
    await expect(dialog(page)).toHaveCount(0);
    state.wait = null;
    await button(page, "Add site").click();
    await expect(field(page, "name")).toHaveValue("");
    await field(page, "name").fill("West wing");
    await send(page, "Add site");
    await expect(part(page, "Sites").getByRole("listitem")).toHaveCount(3);
    expect(state.calls).toHaveLength(2);
    expect(state.calls[1]!.body.id).not.toBe(state.calls[0]!.body.id);
  });

  // Two changes on their way together. Each case: which one the server handles first, and whose answer arrives first.
  for (const [stored, arrives] of [["site", "contact"], ["contact", "site"], ["site", "site"], ["contact", "contact"]] as const) {
    test(`two changes at once: the ${stored} is stored first and the answer of the ${arrives} comes first`, async ({ page }) => {
      const state = await answer(page);
      const [siteStored, contactStored, siteAnswer, contactAnswer] = [gate(), gate(), gate(), gate()];
      await page.route(/\/(sites|contacts\/c2\/main)$/, async (route) => {
        const isSite = route.request().url().endsWith("/sites");
        await (isSite ? siteStored : contactStored).wait;
        state.wait = (isSite ? siteAnswer : contactAnswer).wait;
        return route.fallback();
      });
      await open(page);
      const before = state.reads;
      await button(page, "Add a site").click();
      await field(page, "name").fill("East wing");
      await send(page, "Add site");
      await page.keyboard.press("Escape");
      await button(page, "Make main contact: Eng. Tarek Example").click();
      const order = stored === "site" ? [siteStored, contactStored] : [contactStored, siteStored];
      order[0]!.open();
      await expect.poll(() => state.calls.length).toBe(1);
      order[1]!.open();
      await expect.poll(() => state.calls.length).toBe(2);
      const ends = (site: boolean) => page.waitForResponse((r) => r.url().endsWith(site ? "/sites" : "/main"));
      const first = ends(arrives === "site");
      (arrives === "site" ? siteAnswer : contactAnswer).open();
      await first;
      const second = ends(arrives !== "site");
      (arrives === "site" ? contactAnswer : siteAnswer).open();
      await second;
      await expect.poll(() => state.reads).toBe(before + 1);
      await expect(part(page, "Sites").getByRole("listitem")).toHaveCount(2);
      await expect(part(page, "Contacts").getByRole("listitem").filter({ hasText: "Eng. Tarek" }).getByText("Main contact", { exact: true })).toBeVisible();
    });
  }

  test("two changes at once and the page cannot be read again: it says so, and Try again repairs it", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    const held = gate();
    state.wait = held.wait;
    await button(page, "Add a site").click();
    await field(page, "name").fill("East wing");
    await send(page, "Add site");
    await expect.poll(() => state.calls.length).toBe(1);
    await page.keyboard.press("Escape");
    await button(page, "Make main contact: Eng. Tarek Example").click();
    await expect.poll(() => state.calls.length).toBe(2);
    state.readFails = true;
    held.open();
    await expect(page.getByText("this page may not show the last changes")).toBeVisible();
    state.readFails = false;
    await button(page, "Try again").click();
    await expect(page.getByText("this page may not show the last changes")).toHaveCount(0);
    await expect(part(page, "Sites").getByRole("listitem")).toHaveCount(2);
    await expect(part(page, "Contacts").getByRole("listitem").filter({ hasText: "Eng. Tarek" }).getByText("Main contact", { exact: true })).toBeVisible();
  });

  for (const [detail, text] of [["site name is used", "already has a site with this name"], ["name is needed", "Type the name of the site."],
    ["unknown time zone", "This time zone cannot be used."]] as const) {
    test(`refused: ${detail}`, async ({ page }) => {
      const state = await answer(page);
      state.refuse = { status: 422, detail };
      await open(page);
      await button(page, "Add a site").click();
      await field(page, "name").fill("Main site");
      await send(page, "Add site");
      await expect(page.getByRole("alert")).toContainText(text);
      await expect(field(page, "name")).toHaveValue("Main site");
    });
  }

  test("the last site cannot be archived", async ({ page }) => {
    const state = await answer(page, { client: TWO });
    state.refuse = { status: 422, detail: "last site" };
    await open(page);
    await button(page, "Archive East wing").click();
    await send(page, "Archive site");
    await expect(dialog(page).getByRole("alert")).toContainText("A client needs at least one site");
  });
});

test("without the permission, or for an archived client, nothing can be changed", async ({ page }) => {
  const names = /^(Add|Edit|Archive|Make main|Undo)/;
  const reading = sessionFor("agent").permissions.filter((one) => one !== "contracts.client.write");
  await answer(page, { client: TWO, permissions: reading });
  await open(page);
  await expect(part(page, "Sites")).toBeVisible();
  await expect(page.getByTestId("client-page").getByRole("button", { name: names })).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
  await answer(page, { client: { ...TWO, archived_at: "2027-01-05T09:00:00Z", archived_by: "Omar Example" } });
  await open(page);
  await expect(button(page, "Restore client")).toBeVisible();
  await expect(page.getByTestId("client-page").getByRole("button", { name: names })).toHaveCount(0);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        const state = await answer(page, { client: { ...TWO, contacts: [...ONE.contacts, contact("c3",
          "Prof. A Very Long Made-up Name Of A Contact That Does Not Fit", { site_id: "s2", site: "East wing", email: "a.very.long.made-up.address@radiology.example.com" })] } });
        const problems: Record<string, string[]> = {};
        const look = async (name: string) => {
          problems[name] = await unreadable(page);
          expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0);
          if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/cli2-${name}-${theme}-${width}.png`, fullPage: true });
        };
        await open(page);
        await button(page, "Make main contact: Eng. Tarek Example").click();
        await expect(said(page)).toContainText("is now the main contact");
        // The link is under the name, also under a short one.
        const row = part(page, "Contacts").getByRole("listitem").first();
        const [name, link] = [await row.getByText("Dr. Mona Example", { exact: true }).boundingBox(), await row.getByText("Make main contact", { exact: true }).boundingBox()];
        expect(link!.y).toBeGreaterThanOrEqual(name!.y + name!.height);
        await look("page");
        await button(page, "Edit East wing").click();
        await field(page, "city").fill("Mansoura");
        state.first("sites", "s2", { city: "Mansoura East" });
        await send(page, "Save");
        await expect(dialog(page).locator("[data-saved-value]")).toBeVisible();
        await look("site");
        await send(page, "Discard my changes");
        await button(page, "Edit Dr. Mona Example").click();
        await expect(field(page, "main")).toBeVisible();
        await look("contact");
        await send(page, "Cancel");
        await button(page, "Archive Dr. Mona Example").click();
        await expect(dialog(page)).toContainText("Archive Dr. Mona Example?");
        await look("archive");
        expect(problems).toEqual({ page: [], site: [], contact: [], archive: [] });
      });
    }
  }
});
