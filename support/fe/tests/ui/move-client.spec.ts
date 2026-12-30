// Moving a duplicate client (CON-12) in a real browser. The API is answered here with made-up data.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const DUP = "00000000-0000-4000-8000-000000000001";
const RIGHT = "00000000-0000-4000-8000-000000000002";
const site = (id: string, name: string) => ({ id, name, city: "Giza", address: null, time_zone: "Africa/Cairo", note: null,
  version: 1 });
const client = (id: string, name: string) => ({
  id, name, name_ar: null, legal_name: null, tax_number: null, address: null, city: "Giza", phone: null, note: null,
  archived_at: null as string | null, archived_by: null as string | null, added_at: "2027-01-04T08:12:00Z",
  added_by: "Omar Example", version: 1, sites: [site("s1", "Main site")], contacts: [], products: [],
  moved_to: null as { id: string; name: string } | null,
});
const dup = client(DUP, "Olive Example Clin.");
const right = client(RIGHT, "Olive Example Clinic");
const party = (of: typeof dup, sites: number) => ({ id: of.id, name: of.name, city: "Giza", sites, contacts: 1,
  product_lines: 2 });
const PREVIEW = {
  duplicate: party(dup, 2), right: party(right, 3),
  sites: [{ id: "d1", name: "Main site", products: 1, same_name_as: null },
    { id: "d2", name: "East wing", products: 1, same_name_as: "r2" }],
  right_sites: [{ id: "r1", name: "Outpatient clinic" }, { id: "r2", name: "East wing" }],
  contracts: ["AGR-2026-0335"], right_contracts: 4, bought_through: 0, billed_to: 0, tickets: 2, overlaps: [] as unknown[],
  seen: [{ kind: "client", id: DUP, version: 1 }], preview_id: "a".repeat(64), done: false,
};
const OVERLAP = { site_name: "East wing", product_name: "Example Viewer", covers: [dup, right].map((of, i) => ({
  client_name: of.name, line_id: `l${i}`, agreement_id: `a${i}`, agreement_number: `AGR-2026-010${i}`, kind: "annual",
  start_date: "2026-12-01", end_date: "2027-11-30" })) };

type Body = Record<string, unknown>;
const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, options: { role?: RoleName; moved?: boolean } = {}) {
  const state = {
    saved: [] as Body[], previews: [] as Body[], overlaps: [] as unknown[], preview: PREVIEW,
    refuse: null as { status: number; body: unknown } | null,
  };
  const old = options.moved ? { ...dup, archived_at: "2027-01-05T09:00:00Z", archived_by: "Mona Example",
    moved_to: { id: RIGHT, name: right.name } } : dup;
  await page.route("**/api/session", (r) => json(r, sessionFor(options.role ?? "manager")));
  await page.route("**/api/clients/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/opened")) return r.fulfill({ status: 204 });
    if (path.endsWith("/search")) {
      const row = (id: string, name: string, moved_from: string | null) => ({ id, name, name_ar: null, city: "Giza",
        phone: null, main_contact: null, archived: false, moved_from });
      return json(r, { total: 2, exact: false, clients: [row(DUP, dup.name, null), row(RIGHT, right.name, dup.name)] });
    }
    return json(r, path.endsWith(RIGHT) ? right : old);
  });
  await page.route("**/api/agreements/clients", (r) => json(r, { total: 0, rows: [] }));
  await page.route("**/api/contracts/move-client/preview", (r) => {
    const body = r.request().postDataJSON() as Body & { joins: unknown[] };
    state.previews.push(body);
    return json(r, { ...state.preview, overlaps: body.joins.length ? state.overlaps : [] });
  });
  await page.route("**/api/contracts/move-client", (r) => {
    state.saved.push(r.request().postDataJSON() as Body);
    return state.refuse ? json(r, state.refuse.body, state.refuse.status) : json(r, { client_id: RIGHT });
  });
  return state;
}

const window_ = (page: Page) => page.getByRole("dialog", { name: /duplicate client|Someone else/ });
const button = (page: Page, name: string) => window_(page).getByRole("button", { name, exact: true });

async function toCheck(page: Page): Promise<void> {
  await page.goto(`/contracts/clients/${DUP}`);
  await page.getByRole("button", { name: "Move to another client" }).click();
  await window_(page).getByRole("combobox").fill("olive");
  await window_(page).getByRole("option", { name: /Olive Example Clinic/ }).click();
  await button(page, "Next: sites").click();
  await button(page, "Next: check").click();
}

test("a manager moves a duplicate: sites, the check, a reason, then the right client", async ({ page }) => {
  const state = await answer(page);
  await page.goto(`/contracts/clients/${DUP}`);
  await page.getByRole("button", { name: "Move to another client" }).click();
  await expect(button(page, "Next: sites")).toBeDisabled();
  await window_(page).getByRole("combobox").fill("olive");
  await expect(window_(page).getByText("“Olive Example Clin.” was moved here")).toBeVisible();
  await expect(window_(page).getByRole("option")).toHaveCount(1); // never the client that is being moved
  await window_(page).getByRole("option", { name: /Olive Example Clinic/ }).click();
  await expect(window_(page)).toContainText("Sites: 3 · Contracts: 4");
  await button(page, "Next: sites").click();
  const east = window_(page).getByRole("group", { name: /East wing/ });
  await expect(east.getByRole("radio", { name: /Keep as a separate site/ })).toBeDisabled();
  await expect(east.getByRole("radio", { name: /same as/ })).toBeChecked();
  await expect(east.getByLabel("Which site?")).toHaveText("East wing");
  await expect(window_(page).getByRole("group", { name: /Main site/ }).getByRole("radio", { name: /Keep/ })).toBeChecked();
  await button(page, "Next: check").click();
  await expect(window_(page)).toContainText("Added: Main site. Joined: East wing → East wing");
  await expect(window_(page)).toContainText("AGR-2026-0335");
  await expect(window_(page)).toContainText(/Tickets\s*2/);
  await expect(window_(page)).toContainText("This cannot be undone.");
  await button(page, "Move and archive").click();
  await expect(window_(page).getByRole("alert")).toHaveText("Write why you move it.");
  expect(state.saved).toEqual([]);
  await window_(page).getByLabel("Why?").fill("Entered twice by mistake");
  await button(page, "Move and archive").click();
  await expect(page).toHaveURL(new RegExp(`${RIGHT}$`));
  await expect(page.getByTestId("moved-here")).toHaveText(
    "Moved from Olive Example Clin. by Mona Example today. Sites: 2 · Contacts: 1 · Product lines: 2 · Contracts: 1");
  await expect(window_(page)).toBeHidden();
  expect(state.saved).toEqual([{ duplicate_id: DUP, right_id: RIGHT, joins: [{ site_id: "d2", same_as: "r2" }],
    seen: PREVIEW.seen, preview_id: PREVIEW.preview_id, reason: "Entered twice by mistake" }]);
});

test("overlapping cover stops the move and shows both covers", async ({ page }) => {
  const state = await answer(page);
  state.overlaps = [OVERLAP];
  await toCheck(page);
  await expect(window_(page).getByRole("alert")).toContainText("East wing has Example Viewer covered on both clients.");
  await expect(window_(page).getByRole("row")).toHaveCount(3);
  await expect(window_(page)).toContainText("Nothing has moved.");
  await expect(button(page, "Move and archive")).toBeHidden();
  await button(page, "Back").click();
  await expect(window_(page).getByRole("group", { name: /East wing/ })).toBeVisible();
});

test("changed by someone else: nothing is saved, and the latest is loaded to try again", async ({ page }) => {
  const state = await answer(page);
  state.refuse = { status: 409, body: { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 2 } };
  await toCheck(page);
  await window_(page).getByLabel("Why?").fill("Entered twice");
  await button(page, "Move and archive").click();
  await expect(window_(page)).toContainText("Omar Example changed a record");
  const before = state.previews.length;
  await button(page, "Load the latest").click();
  await expect(window_(page).getByRole("group", { name: /East wing/ })).toBeVisible();
  expect(state.previews.length).toBe(before + 1);
});

test("a chosen site that is gone is not replaced: it is chosen again, and the reason written again", async ({ page }) => {
  const state = await answer(page);
  state.refuse = { status: 409, body: { detail: "changed by someone else", saved_by: null, minutes_ago: 1 } };
  await toCheck(page);
  await window_(page).getByLabel("Why?").fill("Entered twice");
  await button(page, "Move and archive").click();
  state.refuse = null;
  state.preview = { ...PREVIEW, right_sites: [{ id: "r1", name: "Outpatient clinic" }],
    sites: PREVIEW.sites.map((s) => ({ ...s, same_name_as: null })) };
  await button(page, "Load the latest").click();
  const east = window_(page).getByRole("group", { name: /East wing/ });
  await expect(east.getByRole("alert")).toContainText("Choose again");
  await expect(east.getByRole("radio", { checked: true })).toHaveCount(0);
  await expect(button(page, "Next: check")).toBeDisabled();
  await east.getByRole("radio", { name: /same as/ }).check();
  await expect(button(page, "Next: check")).toBeDisabled();
  await east.getByRole("combobox", { name: "Which site?" }).click();
  await page.getByRole("option", { name: "Outpatient clinic" }).click();
  await button(page, "Next: check").click();
  await expect(window_(page)).toContainText("East wing → Outpatient clinic");
  await expect(window_(page).getByLabel("Why?")).toHaveValue("");
});

test("a name taken at the right client after the sites were chosen keeps the person on Sites", async ({ page }) => {
  const state = await answer(page);
  await page.goto(`/contracts/clients/${DUP}`);
  await page.getByRole("button", { name: "Move to another client" }).click();
  await window_(page).getByRole("combobox").fill("olive");
  await window_(page).getByRole("option", { name: /Olive Example Clinic/ }).click();
  await button(page, "Next: sites").click();
  const main = window_(page).getByRole("group", { name: /Main site/ });
  await expect(main.getByRole("radio", { name: /Keep/ })).toBeChecked();
  state.preview = { ...PREVIEW, sites: PREVIEW.sites.map((s) => (s.id === "d1" ? { ...s, same_name_as: "r1" } : s)) };
  await button(page, "Next: check").click();
  await expect(main.getByRole("alert")).toContainText("Choose again");
  await expect(window_(page)).not.toContainText("What moves");
  await expect(button(page, "Next: check")).toBeDisabled();
});

for (const how of ["as previewed", "another way"]) {
  test(`already moved ${how}: nothing is saved, and no credit is taken`, async ({ page }) => {
    const state = await answer(page);
    await page.goto(`/contracts/clients/${DUP}`);
    await page.getByRole("button", { name: "Move to another client" }).click();
    if (how === "as previewed") state.preview = { ...PREVIEW, done: true, preview_id: "" };
    else {
      await page.route("**/api/contracts/move-client/preview", (r) =>
        json(r, { detail: "already moved differently", overlaps: [] }, 422));
      await page.route(`**/api/clients/${DUP}`, (r) => json(r, { ...dup, moved_to: { id: RIGHT, name: right.name } }));
    }
    await window_(page).getByRole("combobox").fill("olive");
    await window_(page).getByRole("option", { name: /Olive Example Clinic/ }).click();
    await expect(window_(page)).toContainText("was already moved to Olive Example Clinic");
    await expect(button(page, "Next: sites")).toBeHidden();
    await button(page, "Open Olive Example Clinic").click();
    await expect(page).toHaveURL(new RegExp(`${RIGHT}$`));
    await expect(page.getByTestId("moved-here")).toBeHidden();
    expect(state.saved).toEqual([]);
  });
}

test("a person who may move but not change clients still has the button", async ({ page }) => {
  await answer(page);
  const session = sessionFor("manager");
  await page.route("**/api/session", (r) => json(r, { ...session,
    permissions: session.permissions.filter((p) => p !== "contracts.client.write") }));
  await page.goto(`/contracts/clients/${DUP}`);
  await expect(page.getByRole("button", { name: "Move to another client" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Edit|Archive|Add a site)$/ })).toHaveCount(0);
});

test("no answer to the save: it can be pressed again, with the same preview", async ({ page }) => {
  const state = await answer(page);
  state.refuse = { status: 500, body: { detail: "x" } };
  await toCheck(page);
  await window_(page).getByLabel("Why?").fill("Entered twice");
  await button(page, "Move and archive").click();
  await expect(window_(page).getByRole("alert")).toContainText("Not saved");
  state.refuse = null;
  await button(page, "Move and archive").click();
  await expect(page.getByTestId("moved-here")).toBeVisible();
  expect(state.saved[1]).toEqual(state.saved[0]);
});

test("the page of a moved duplicate only says where everything is", async ({ page }) => {
  await answer(page, { moved: true });
  await page.goto(`/contracts/clients/${DUP}`);
  const old = page.getByTestId("client-moved");
  await expect(old).toContainText("Moved on 5 January 2027 by Mona Example");
  await expect(old).toContainText("Moved to Olive Example Clinic");
  await expect(page.getByRole("button", { name: /Restore|Archive|Edit|Move/ })).toHaveCount(0);
  await old.getByRole("link", { name: "Open Olive Example Clinic" }).click();
  await expect(page).toHaveURL(new RegExp(`${RIGHT}$`));
  await expect(page.getByTestId("client-page")).toBeVisible();
});

test("moving is only for managers", async ({ page }) => {
  await answer(page, { role: "officer" });
  await page.goto(`/contracts/clients/${DUP}`);
  await expect(page.getByTestId("client-page")).toBeVisible();
  await expect(page.getByRole("button", { name: "Move to another client" })).toHaveCount(0);
});

for (const theme of THEMES) {
  test(`readable, ${theme}`, async ({ page }) => {
    await useTheme(page, theme);
    const state = await answer(page);
    const shot = async (name: string) => {
      expect(await unreadable(page), name).toEqual([]);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}-${theme}.png` });
    };
    await page.goto(`/contracts/clients/${DUP}`);
    await page.getByRole("button", { name: "Move to another client" }).click();
    await shot("1-search");
    await window_(page).getByRole("combobox").fill("olive");
    await window_(page).getByRole("option", { name: /Olive Example Clinic/ }).click();
    await expect(window_(page)).toContainText("Sites: 3");
    await shot("2-picked");
    await button(page, "Next: sites").click();
    await expect(window_(page).getByRole("group", { name: /East wing/ })).toBeVisible();
    await shot("3-sites");
    state.overlaps = [OVERLAP];
    await button(page, "Next: check").click();
    await expect(window_(page).getByRole("row")).toHaveCount(3);
    await shot("4-overlap");
    state.overlaps = [];
    await button(page, "Back").click();
    await button(page, "Next: check").click();
    await expect(window_(page)).toContainText("What moves");
    await shot("5-check");
    state.refuse = { status: 409, body: { detail: "changed by someone else", saved_by: "Omar Example", minutes_ago: 2 } };
    await window_(page).getByLabel("Why?").fill("Entered twice");
    await button(page, "Move and archive").click();
    await expect(button(page, "Load the latest")).toBeVisible();
    await shot("6-taken");
    state.refuse = null;
    await button(page, "Load the latest").click();
    await button(page, "Next: check").click();
    await window_(page).getByLabel("Why?").fill("Entered twice");
    await button(page, "Move and archive").click();
    await expect(page.getByTestId("moved-here")).toBeVisible();
    await shot("7-done");
  });
}

test("the page of a moved duplicate on screen", async ({ page }) => {
  await answer(page, { moved: true });
  await page.goto(`/contracts/clients/${DUP}`);
  await expect(page.getByTestId("client-moved")).toBeVisible();
  expect(await unreadable(page)).toEqual([]);
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/8-old.png` });
  await page.setViewportSize({ width: 390, height: 800 });
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/9-old-phone.png` });
});
