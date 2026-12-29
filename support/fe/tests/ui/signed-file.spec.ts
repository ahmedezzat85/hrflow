// The signed file of a contract (CON-10) in a real browser. The API is answered here with made-up files.
import { expect, test, type Page, type Route } from "@playwright/test";

import { THEMES, unreadable, useTheme } from "./readable";
import { sessionFor, type RoleName } from "./roles";

const ID = "00000000-0000-4000-8000-000000000201";
const waitingCover = { state: "waiting", note: "waits_release", on: null, days: null };
const CONTRACT = {
  id: ID, number: "AGR-2026-0311", version: 2, status: "agreed", client_id: "client-1",
  client_name: "Example Radiology Center", billed_to_id: null, billed_to_name: null, owner_id: "staff-1",
  owner_name: "Dina Example", follow_up_on: null, currency: "EGP", pricing: "total", total: "120000.00",
  start_date: "2026-12-01", end_date: "2027-11-30", cover: waitingCover, sla_policy_name: "Standard",
  closed_reason: null, closed_by_name: null, closed_on: null, lines: [], history: [],
};
const file = (n: number, state = "ready", name = `signed-${n}.pdf`) =>
  ({ id: `file-${n}`, name, size: 1000, added_at: "2026-12-02T22:30:00Z", added_by: "Dina Example", state });
const PDF = { name: "made-up.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 made up") };

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page: Page, files: object[], role: RoleName = "officer",
                      upload: (route: Route) => unknown = (r) => json(r, { files: [file(2, "waiting"), ...files] })) {
  await page.route("**/api/session", (r) => json(r, sessionFor(role)));
  await page.route("**/api/agreements/*/page", (r) => json(r, CONTRACT));
  await page.route("**/api/agreements/*/files?*", upload);
  await page.route("**/api/agreements/*/files", (r) => json(r, { files }));
  await page.goto(`/contracts/contracts/${ID}`);
}

const card = (page: Page) => page.getByTestId("signed-file");

async function send(page: Page, button = "Add signed file") {
  await card(page).getByRole("button", { name: button }).click();
  const window = page.getByRole("dialog");
  await window.locator("input[type=file]").setInputFiles(PDF);
  await expect(window.getByRole("button", { name: "Upload" })).toBeDisabled();
  await window.getByRole("checkbox").check();
  await window.getByRole("button", { name: "Upload" }).click();
}

test("no file yet: one is added after the patient check, and waits to be checked", async ({ page }) => {
  let sent: { url: string; name: string | undefined; type: string | undefined; body: string } | undefined;
  await answer(page, [], "officer", (r) => {
    const q = r.request();
    sent = { url: q.url(), name: q.headers()["x-file-name"], type: q.headers()["content-type"],
      body: q.postData() ?? "" };
    return json(r, { files: [file(1, "waiting", "made-up.pdf")] });
  });
  await expect(card(page)).toContainText("No signed file yet");
  await send(page);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card(page)).toContainText("made-up.pdf");
  await expect(card(page)).toContainText("Waiting to be checked");
  await expect(card(page).getByRole("button", { name: "Open" })).toHaveCount(0);
  await expect(card(page).getByRole("button", { name: "Check again" })).toBeVisible();
  expect(sent).toMatchObject({ name: "made-up.pdf", type: "application/pdf", body: "%PDF-1.4 made up" });
  expect(sent!.url).toContain("no_patient_information=true");
});

test("a file that is not a PDF, or too large, is not sent", async ({ page }) => {
  await answer(page, []);
  await card(page).getByRole("button", { name: "Add signed file" }).click();
  const window = page.getByRole("dialog");
  const field = window.locator("input[type=file]");
  await field.setInputFiles({ ...PDF, name: "made-up.docx" });
  await expect(window).toContainText("Only a PDF file can be added.");
  await field.setInputFiles({ ...PDF, buffer: Buffer.alloc(20 * 1024 * 1024 + 1) });
  await expect(window).toContainText("larger than 20 MB");
  await expect(window.getByRole("button", { name: "Upload" })).toBeDisabled();
});

test("the tick is for one file: another choice or drop clears it", async ({ page }) => {
  await answer(page, []);
  await card(page).getByRole("button", { name: "Add signed file" }).click();
  const window = page.getByRole("dialog");
  const field = window.locator("input[type=file]");
  const tick = window.getByRole("checkbox");
  const upload = window.getByRole("button", { name: "Upload" });
  await expect(tick).toBeDisabled();
  await field.setInputFiles(PDF);
  await tick.check();
  await field.setInputFiles({ ...PDF, name: "other.pdf" });
  await expect(tick).not.toBeChecked();
  await expect(upload).toBeDisabled();
  await tick.check();
  const dropped = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["%PDF-1.4"], "dropped.pdf", { type: "application/pdf" }));
    return data;
  });
  await window.getByTestId("drop-file").dispatchEvent("drop", { dataTransfer: dropped });
  await expect(window).toContainText("dropped.pdf");
  await expect(tick).not.toBeChecked();
  await expect(upload).toBeDisabled();
  await tick.check();
  await field.setInputFiles({ ...PDF, name: "made-up.docx" });
  await expect(tick).not.toBeChecked();
  await expect(tick).toBeDisabled();
});

test("a refused file is named, and nothing else changes", async ({ page }) => {
  await answer(page, [], "officer", (r) => json(r, { detail: "did not pass the check" }, 422));
  await send(page);
  await expect(card(page).getByRole("alert")).toContainText("The file was refused");
  await expect(card(page)).toContainText("No signed file yet");
  await expect(card(page).getByRole("button", { name: "Choose another file" })).toBeVisible();
});

test("a failed upload keeps the window and what was chosen", async ({ page }) => {
  await answer(page, [], "officer", (r) => json(r, {}, 503));
  await send(page);
  await expect(page.getByRole("dialog")).toContainText("Not saved. Try again.");
  await expect(page.getByRole("dialog")).toContainText("made-up.pdf");
  await expect(page.getByRole("dialog").getByRole("button", { name: "Upload" })).toBeEnabled();
});

test("replace keeps earlier versions, and a ready file downloads", async ({ page }) => {
  await answer(page, [file(2), file(1), file(0, "waiting")]);
  await page.route("**/api/agreements/*/files/*/open", (r) =>
    r.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-1.4 made up" }));
  await expect(card(page)).toContainText("Added 3 Dec 2026 by Dina Example");
  const download = page.waitForEvent("download");
  await card(page).getByRole("button", { name: "Open", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("signed-2.pdf");
  await card(page).getByRole("button", { name: "Replace" }).click();
  await expect(page.getByRole("dialog")).toContainText("The present file is kept under “Earlier versions”.");
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await card(page).getByRole("button", { name: "Earlier versions (2)" }).click();
  const window = page.getByRole("dialog");
  await expect(window.locator("li")).toHaveCount(2);
  await expect(window.getByRole("button", { name: /Open/ })).toHaveCount(1);
  await expect(window).toContainText("Every opening of a file is recorded.");
});

test("a file that does not open says so, and a reader is offered no upload", async ({ page }) => {
  await answer(page, [file(1)], "viewer");
  await page.route("**/api/agreements/*/files/*/open", (r) => json(r, {}, 500));
  await expect(card(page).getByRole("button", { name: "Replace" })).toHaveCount(0);
  await card(page).getByRole("button", { name: "Open" }).click();
  await expect(card(page).getByRole("alert")).toContainText("could not be opened");
});

test("a list that cannot be read is not shown as no file", async ({ page }) => {
  await answer(page, []);
  await page.unroute("**/api/agreements/*/files");
  await page.route("**/api/agreements/*/files", (r) => json(r, {}, 500));
  await page.reload();
  await expect(card(page)).toContainText("The file could not be read.");
  await expect(card(page)).not.toContainText("No signed file yet");
});

for (const theme of THEMES) {
  for (const width of [1440, 390]) {
    test(`${theme} ${width}px: card and windows can be read and fit`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      const long = "Example-signed-contract-".repeat(6) + ".pdf";
      await answer(page, [file(2, "ready", long), file(1, "ready", long)]);
      const shot = async (name: string) => {
        expect(await unreadable(page)).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}-${theme}-${width}.png` });
      };
      await card(page).scrollIntoViewIfNeeded();
      await shot("card");
      await card(page).getByRole("button", { name: "Replace" }).click();
      await page.getByRole("dialog").locator("input[type=file]").setInputFiles({ ...PDF, name: long });
      await shot("replace");
      await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
      await card(page).getByRole("button", { name: "Earlier versions (1)" }).click();
      await shot("versions");
    });
  }
}
