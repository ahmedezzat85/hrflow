// The new contract form (CON-1d): what is chosen so far, and what follows from it. Nothing is saved until the last step.
import type { components } from "@/api/schema";
import type { Chosen, ClientPage } from "@/clients/client";
import { t } from "@/i18n";

import { dateText } from "./contract";

export type Bought = "not_set" | "direct" | "distributor";
export type Clash = components["schemas"]["Clash"];
export type DraftLine = components["schemas"]["LineTyped"];

/** Held by the window, so that "Back" keeps everything. */
export interface Draft {
  client: Chosen | null;
  startsOn: string;
  endsOn: string;
  ticked: string[]; // `lineKey`s
  seen: Record<string, string>; // the `purchase` of each, as it was on the screen when ticked
  bought: Bought; // for the ticked products the client does not have yet
  distributor: { id: string; name: string } | null;
}

export const lineKey = (siteId: string, productId: string): string => `${siteId}|${productId}`;

/** One year from today, the end date included: 29 Dec 2026 to 28 Dec 2027. Both can be changed. */
export function newDraft(now = new Date()): Draft {
  const startsOn = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(now);
  const end = new Date(`${startsOn}T00:00:00Z`);
  end.setUTCFullYear(end.getUTCFullYear() + 1);
  end.setUTCDate(end.getUTCDate() - 1);
  return { client: null, startsOn, endsOn: end.toISOString().slice(0, 10), ticked: [], seen: {}, bought: "direct",
    distributor: null };
}

/** What a tick stands for: the product the client has there, and how it was bought, or one that is new to them. */
export function purchase(client: ClientPage, key: string): string {
  const has = client.products.find((line) => lineKey(line.site_id, line.product_id) === key);
  if (!has) return "new";
  return [has.id, has.bought, has.distributor?.id, has.distributor?.archived].join("|");
}

/** The ticked lines as the server takes them. A product the client does not have says how it was bought. */
export function draftLines(draft: Draft, client: ClientPage): DraftLine[] {
  return draft.ticked.map((key) => {
    const [site_id = "", product_id = ""] = key.split("|");
    const has = client.products.some((line) => line.site_id === site_id && line.product_id === product_id);
    const bought = has ? "not_set" : draft.bought;
    return { site_id, product_id, bought,
      distributor_id: bought === "distributor" ? (draft.distributor?.id ?? null) : null };
  });
}

export const MOST_LINES = 200; // as the server takes (deal_routes.py)

/** Who pays unless staff say otherwise: the distributor the ticked products came through, else the client. Nothing is
 *  filled in when they came through different ones, or one of them is archived or the client itself. */
export function billedDefault(draft: Draft, client: ClientPage): string | null {
  const payers = new Set(draftLines(draft, client).map((line) => {
    const has = client.products.find((one) => one.site_id === line.site_id && one.product_id === line.product_id);
    const seller: { id: string; archived?: boolean } | null = has ? has.distributor
      : line.distributor_id ? draft.distributor : null;
    if (!seller) return client.id;
    return seller.archived || seller.id === client.id ? null : seller.id;
  }));
  if (payers.size === 0) return client.id;
  return payers.size === 1 ? [...payers][0]! : null;
}

const KINDS = ["annual", "free_first_year", "cloud", "free", "grace"] as const;

/** "Already covered: free first year until 14 May 2027". */
export function coveredText(clash: Clash): string {
  const kind = KINDS.find((one) => one === clash.kind);
  const what = kind === "annual" && clash.number ? clash.number : t(`newContract.kind.${kind ?? "other"}`);
  return clash.end_date
    ? t("newContract.covered", { what, date: dateText(clash.end_date, "long") })
    : t("newContract.coveredNoEnd", { what });
}
