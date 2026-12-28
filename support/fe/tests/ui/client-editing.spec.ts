// Editing, archiving and restoring a client (CLI-1b) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { answerCover } from "./cover-mock";
import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor } from "./roles";

const ID = "00000000-0000-4000-8000-000000000001";
const READ = ["contracts.client.read", "contracts.view", "desk.ticket.read"];
const STORED = {
  id: ID, name: "Cedar Example Hospital", name_ar: null as string | null, legal_name: null as string | null,
  tax_number: "000-000-001" as string | null, address: "3 Example Road" as string | null, city: "Giza" as string | null,
  phone: "+20 100 000 0001" as string | null, note: null as string | null, archived_at: null as string | null,
  archived_by: null as string | null, version: 4, sites: [], contacts: [], products: [],
};
type Client = typeof STORED;
type Call = { what: string; body: Record<string, unknown> };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** An API that checks the version, as the real one does. */
async function answer(page: Page, options: { client?: Partial<Client>; permissions?: string[] } = {}) {
  const state = { client: { ...STORED, ...options.client } as Client, calls: [] as Call[], fail: 0, why: "x", urls: [] as string[],
    wait: null as Promise<void> | null,
    /** What another person does before the next change arrives. */
    first(change: Partial<Client>) { this.client = { ...this.client, ...change, version: this.client.version + 1 }; } };
  const session = sessionFor("agent");
  page.on("request", (r) => state.urls.push(r.url()));
  await answerCover(page);
  await page.route("**/api/session", (r) => json(r, { ...session, permissions: options.permissions ?? [...session.permissions, "contracts.client.write"] }));
  await page.route(`**/api/clients/${ID}**`, async (route) => {
    const request = route.request();
    const what = new URL(request.url()).pathname.replace(`/api/clients/${ID}`, "").slice(1);
    if (request.method() === "GET") return json(route, state.client);
    if (what === "opened") return route.fulfill({ status: 204 });
    const body = request.postDataJSON() as Record<string, unknown>;
    state.calls.push({ what: what || "save", body });
    if (state.wait) await state.wait;
    if (state.fail) return json(route, { detail: state.why }, state.fail);
    if (body.version !== state.client.version) {
      return json(route, { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 20 }, 409);
    }
    const change = what === "archive" ? { archived_at: "2027-01-05T10:00:00Z", archived_by: "Mona Example" }
      : what === "restore" ? { archived_at: null, archived_by: null }
        : Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v === "" ? null : v]));
    state.first(change as Partial<Client>);
    return json(route, state.client);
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
const heading = (page: Page) => page.getByTestId("client-page").getByRole("heading", { level: 2 });

test.describe("editing", () => {
  for (const app of ["contracts", "desk"]) {
    test(`from the keyboard alone, in ${app}: every field goes with the version, and the page shows what is stored`, async ({ page }) => {
      const state = await answer(page);
      await open(page, app);
      await button(page, "Edit details").focus();
      await page.keyboard.press("Enter");
      await expect(field(page, "name")).toBeFocused();
      await expect(field(page, "name")).toHaveValue("Cedar Example Hospital");
      await page.keyboard.press("ControlOrMeta+a");
      await page.keyboard.type("Cedar Example Clinic");
      await page.keyboard.press("Tab");
      await page.keyboard.type("الأرز");
      await page.keyboard.press("Enter");
      await expect(dialog(page)).toHaveCount(0);
      expect(state.calls).toEqual([{ what: "save", body: { name: "Cedar Example Clinic", name_ar: "الأرز", legal_name: "",
        tax_number: "000-000-001", address: "3 Example Road", city: "Giza", phone: "+20 100 000 0001", note: "", version: 4 } }]);
      await expect(heading(page)).toContainText("Cedar Example Clinic");
      await expect(button(page, "Edit details")).toBeFocused();
      for (const url of state.urls) expect(decodeURIComponent(url).toLowerCase()).not.toContain("cedar");
    });
  }

  test("only the name is needed, and the note asks for no patient information", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await expect(dialog(page).getByText("Do not write patient information.")).toBeVisible();
    await expect(dialog(page).locator("[required]")).toHaveCount(1);
    await field(page, "name").fill("");
    await button(page, "Save").click();
    await expect(dialog(page)).toBeVisible();
    expect(state.calls).toEqual([]);
    state.fail = 422;
    state.why = "name is needed";
    await field(page, "name").fill("   ");
    await button(page, "Save").click();
    await expect(dialog(page)).toContainText("Type the name of the client.");
  });

  test("Cancel stores nothing, and the window starts again from what is stored", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "city").fill("Cairo");
    await button(page, "Cancel").click();
    await button(page, "Edit details").click();
    await expect(field(page, "city")).toHaveValue("Giza");
    expect(state.calls).toEqual([]);
  });

  test("a failed save keeps what was typed, and a double press saves once", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "city").fill("Cairo");
    for (const [status, text] of [[500, "Check your connection"], [403, "You do not have permission"], [404, "was not found"]] as const) {
      state.fail = status;
      await button(page, "Save").click();
      await expect(dialog(page)).toContainText(text);
      await expect(field(page, "city")).toHaveValue("Cairo");
    }
    state.fail = 0;
    let release: () => void = () => undefined;
    state.wait = new Promise<void>((r) => (release = r));
    const before = state.calls.length;
    await dialog(page).locator("form").evaluate((form: HTMLFormElement) => { form.requestSubmit(); form.requestSubmit(); });
    await expect.poll(() => state.calls.length).toBe(before + 1);
    release();
    await expect(dialog(page)).toHaveCount(0);
    expect(state.calls).toHaveLength(before + 1);
  });
});

test.describe("someone else saved first", () => {
  test("a late answer to a closed window: the reopened form keeps its version, and never undoes that save", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "city").fill("Cairo");
    let release: () => void = () => undefined;
    state.wait = new Promise<void>((r) => (release = r));
    await button(page, "Save").click();
    await expect.poll(() => state.calls.length).toBe(1);
    await page.keyboard.press("Escape");
    await expect(dialog(page)).toHaveCount(0);
    await button(page, "Edit details").click();
    await expect(field(page, "city")).toHaveValue("Giza"); // not saved yet
    await field(page, "phone").fill("+20 100 000 0777");
    state.wait = null;
    release();
    await expect(page.getByTestId("client-page")).toContainText("Cairo"); // the page has the answer
    await expect(dialog(page)).toBeVisible();
    await button(page, "Save").click();
    await expect(dialog(page)).toContainText("Not saved");
    await expect(field(page, "city")).toHaveValue("Cairo");
    await expect(field(page, "phone")).toHaveValue("+20 100 000 0777");
    await button(page, "Save again").click();
    await expect(dialog(page)).toHaveCount(0);
    expect(state.calls.map((c) => c.body.version)).toEqual([4, 4, 5]);
    expect(state.client).toMatchObject({ city: "Cairo", phone: "+20 100 000 0777", version: 6 });
  });

  test("two saves in between: no name next to a value that may be another person's", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "phone").fill("+20 100 000 0777");
    state.first({ phone: "+20 100 000 0888" });
    state.first({ city: "Cairo" });
    await button(page, "Save").click();
    await expect(dialog(page)).toContainText("Now saved: +20 100 000 0888");
    await expect(dialog(page)).not.toContainText("Omar Example saved:");
  });

  test("says who, keeps what I typed, marks what they changed, and Save again saves on the new version", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "phone").fill("+20 100 000 0777");
    state.first({ phone: "+20 100 000 0888", city: "Cairo" });
    await button(page, "Save").click();
    await expect(dialog(page)).toContainText("Omar Example saved this 20 minutes ago.");
    await expect(field(page, "phone")).toHaveValue("+20 100 000 0777"); // mine, with theirs under it
    await expect(dialog(page)).toContainText("Omar Example saved: +20 100 000 0888");
    await expect(field(page, "city")).toHaveValue("Cairo"); // I did not touch it: theirs
    expect(state.client.phone).toBe("+20 100 000 0888");
    await button(page, "Save again").click();
    await expect(dialog(page)).toHaveCount(0);
    expect(state.calls.map((c) => c.body.version)).toEqual([4, 5]);
    expect(state.client).toMatchObject({ phone: "+20 100 000 0777", city: "Cairo", version: 6 });
  });

  test("Discard my changes leaves theirs on the page", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "name").fill("Mine Example");
    state.first({ name: "Theirs Example" });
    await button(page, "Save").click();
    await button(page, "Discard my changes").click();
    await expect(heading(page)).toContainText("Theirs Example");
    expect(state.calls).toHaveLength(1);
    await button(page, "Edit details").click();
    await expect(field(page, "name")).toHaveValue("Theirs Example");
    await expect(button(page, "Save")).toBeVisible();
  });

  test("they archived the client: it says so, and nothing more can be saved", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Edit details").click();
    await field(page, "name").fill("Mine Example");
    state.first({ archived_at: "2027-01-05T09:40:00Z", archived_by: "Omar Example" });
    await button(page, "Save").click();
    await expect(dialog(page)).toContainText("Someone archived this client meanwhile");
    await expect(field(page, "name")).toHaveValue("Mine Example");
    await expect(button(page, "Save")).toBeDisabled();
    await button(page, "Cancel").click();
    await expect(page.getByTestId("client-archived")).toContainText("By Omar Example");
    await expect(button(page, "Restore client")).toBeVisible();
    expect(state.calls).toHaveLength(1);
  });
});

test.describe("archive and restore", () => {
  test("archive asks first, then the page says who and offers only Restore", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Archive client").click();
    await expect(page.getByRole("dialog", { name: "Archive Cedar Example Hospital?" })).toContainText("Nothing is deleted.");
    await button(page, "Cancel").click();
    expect(state.calls).toEqual([]);
    await button(page, "Archive client").click();
    await dialog(page).getByRole("button", { name: "Archive client" }).click();
    await expect(dialog(page)).toHaveCount(0);
    await expect(page.getByTestId("client-archived")).toContainText("By Mona Example on 5 January 2027.");
    await expect(button(page, "Edit details")).toHaveCount(0);
    await expect(button(page, "Restore client")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("client-archived")).toHaveCount(0);
    await expect(button(page, "Archive client")).toBeFocused();
    expect(state.calls).toEqual([{ what: "archive", body: { version: 4 } }, { what: "restore", body: { version: 5 } }]);
  });

  test("changed meanwhile: the page shows it, and the person decides again", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Archive client").click();
    state.first({ name: "Theirs Example" });
    await dialog(page).getByRole("button", { name: "Archive client" }).click();
    await expect(dialog(page)).toContainText("Someone else changed this client meanwhile.");
    await expect(dialog(page)).toContainText("Archive Theirs Example?");
    expect(state.client.archived_at).toBeNull();
    await dialog(page).getByRole("button", { name: "Archive client" }).click();
    await expect(page.getByTestId("client-archived")).toBeVisible();
  });

  test("someone else archived or restored it already: the page shows that, with no error", async ({ page }) => {
    const state = await answer(page);
    await open(page);
    await button(page, "Archive client").click();
    state.first({ archived_at: "2027-01-05T09:40:00Z", archived_by: "Omar Example" });
    await dialog(page).getByRole("button", { name: "Archive client" }).click();
    await expect(dialog(page)).toHaveCount(0);
    await expect(page.getByTestId("client-archived")).toContainText("By Omar Example");
    state.first({ archived_at: null, archived_by: null });
    await button(page, "Restore client").click();
    await expect(page.getByTestId("client-archived")).toHaveCount(0);
    await expect(page.getByText("Not saved")).toHaveCount(0);
  });

  test("moved while the page was open: Restore says so", async ({ page }) => {
    const state = await answer(page, { client: { archived_at: "2027-01-05T09:40:00Z" } });
    await open(page);
    state.fail = 422;
    state.why = "client was moved";
    await button(page, "Restore client").click();
    await expect(page.getByText("This client was moved to another one, so it cannot be restored.")).toBeVisible();
  });

  test("a refusal the screen does not know does not ask for a name", async ({ page }) => {
    const state = await answer(page, { client: { archived_at: "2027-01-05T09:40:00Z" } });
    await open(page);
    state.fail = 422;
    await button(page, "Restore client").click();
    await expect(page.getByText("This was not accepted. Check what you typed, or reload the page.")).toBeVisible();
    await expect(page.getByText("Type the name of the client.")).toHaveCount(0);
  });

  test("a restore that failed says so on the page", async ({ page }) => {
    const state = await answer(page, { client: { archived_at: "2027-01-05T09:40:00Z", archived_by: "Omar Example" } });
    await open(page);
    state.fail = 500;
    await button(page, "Restore client").click();
    await expect(page.getByText("Check your connection, then try again.")).toBeVisible();
    await expect(button(page, "Restore client")).toBeEnabled();
  });
});

test("without the permission there is no edit, archive or restore", async ({ page }) => {
  const state = await answer(page, { permissions: READ });
  await open(page, "desk");
  for (const name of ["Edit details", "Archive client", "Restore client"]) await expect(button(page, name)).toHaveCount(0);
  state.first({ archived_at: "2027-01-05T09:40:00Z" });
  await page.reload();
  await expect(page.getByTestId("client-archived")).toBeVisible();
  await expect(button(page, "Restore client")).toHaveCount(0);
});

test.describe("readable", () => {
  for (const theme of THEMES) {
    for (const width of [1440, 390]) {
      test(`${theme}, ${width} wide`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        const state = await answer(page);
        const problems: Record<string, string[]> = {};
        const check = async (name: string) => {
          expect(await page.evaluate(() => document.documentElement.scrollWidth), name).toBeLessThanOrEqual(width);
          problems[name] = await unreadable(page);
        };
        await open(page);
        await check("page");
        await button(page, "Edit details").click();
        await expect(field(page, "name")).toBeFocused();
        await check("edit");
        await field(page, "phone").fill("+20 100 000 0777");
        state.first({ phone: "+20 100 000 0888" });
        await button(page, "Save").click();
        await expect(button(page, "Save again")).toBeEnabled();
        await check("conflict");
        await button(page, "Discard my changes").click();
        await button(page, "Archive client").click();
        await expect(dialog(page)).toBeVisible();
        await check("archive");
        await dialog(page).getByRole("button", { name: "Archive client" }).click();
        await expect(button(page, "Restore client")).toBeEnabled();
        state.fail = 500;
        await button(page, "Restore client").click();
        await expect(page.getByText("Not saved")).toBeVisible();
        await check("archived");
        expect(problems).toEqual(Object.fromEntries(Object.keys(problems).map((name) => [name, []])));
      });
    }
  }
});
