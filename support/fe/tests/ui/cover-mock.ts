// The cover answer of the client page (CON-3b), made up. Specs that are about something else answer it empty.
import type { Page } from "@playwright/test";

export const EMPTY_COVER = { day: "2027-01-05", lines: [] as unknown[], contracts: [] as unknown[], billed_to: [] as string[] };

export async function answerCover(page: Page, cover: () => unknown = () => EMPTY_COVER): Promise<void> {
  await page.route("**/api/contracts/clients/*/cover", (route) => route.fulfill({ json: cover() as object }));
}
