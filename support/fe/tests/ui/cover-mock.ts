// The cover answer of the client page (CON-3b), made up. Specs that are about something else answer it empty.
import type { Page } from "@playwright/test";

export const EMPTY_COVER = { day: "2027-01-05", lines: [] as unknown[], contracts: [] as unknown[], billed_to: [] as string[] };

type Row = { id: string; version: number; site_id?: string; product_id?: string };
type Shown = { version: number; sites: Row[]; products: Row[] };

export const coverOf = (client: Shown) => ({
  client_version: client.version,
  sites: client.sites.map(({ id, version }) => ({ id, version })),
  lines: client.products.map(({ id, version, site_id, product_id }) => ({ id, version, site_id, product_id })),
});

/** Like the server, the answer says which versions it is of: those of the client page last given to the browser,
 *  unless the answer of the spec says it itself. */
export async function answerCover(page: Page, cover: () => unknown = () => EMPTY_COVER): Promise<void> {
  let shown: Promise<Shown | null> = Promise.resolve(null);
  page.on("response", (response) => {
    if (!new URL(response.url()).pathname.startsWith("/api/clients/")) return;
    const before = shown;
    shown = response.json().then((body: Partial<Shown>) => (body.sites && body.products ? (body as Shown) : before), () => before);
  });
  // The page's "Tickets" box asks too (TKT-8); specs of it answer for themselves.
  await page.route("**/api/desk/clients/*/tickets", (route) => route.fulfill({ json: { tickets: [] } }));
  await page.route("**/api/contracts/clients/*/cover", async (route) => {
    const client = await shown;
    await route.fulfill({ json: { ...(client && { of: coverOf(client) }), ...(cover() as object) } });
  });
}
