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
  id: string; // made here, so that saving twice saves once
  currency: string;
  pricing: "total" | "per_line";
  total: string;
  amounts: Record<string, string>; // by `lineKey`: the line prices, or a split of the total changed by hand
  billedTo: string | null; // chosen by hand; otherwise `billedDefault`
  names: Record<string, string>; // of the ticked products, by product id
}

export const CURRENCIES = ["EGP", "USD"] as const; // as the server takes (money.py)

/** An amount as typed, in piastres or cents: exact, never floating point. null: not an amount the server takes. */
export function cents(text: string): bigint | null {
  // A comma only separates thousands: "12,50" is refused, never read as 1250.
  const typed = text.trim();
  if (typed.includes(",") && !/^\d{1,3}(,\d{3})+(\.\d*)?$/.test(typed)) return null;
  const found = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(typed.replaceAll(",", ""));
  return found ? BigInt(found[1]!) * 100n + BigInt((found[2] ?? "").padEnd(2, "0")) : null;
}
export const amountText = (value: bigint): string => `${value / 100n}.${String(value % 100n).padStart(2, "0")}`;

/** One total over the lines, as the server shares it (prices.py): the difference goes to the last line. */
export function splitTotal(total: bigint, lines: number): bigint[] {
  if (lines === 0) return [];
  const share = total / BigInt(lines);
  return [...Array<bigint>(lines - 1).fill(share), total - share * BigInt(lines - 1)];
}

export interface Priced {
  total: string | null; // to send, only with one total
  shown: bigint | null; // what the contract comes to
  amounts: (string | null)[]; // to send, one for each line
  problem: "bad" | "split" | null;
}

/** What the typed prices amount to, for the ticked lines in their order. Nothing typed is no price, not an error. */
export function priced(draft: Draft): Priced {
  const typed = draft.ticked.map((key) => (draft.amounts[key] ?? "").trim());
  const each = typed.map((text) => (text ? cents(text) : null));
  const whole = draft.total.trim();
  const total = draft.pricing === "total" && whole ? cents(whole) : null;
  const none = draft.ticked.map(() => null);
  if (typed.some((text, n) => text && each[n] === null) || (draft.pricing === "total" && whole && total === null)) {
    return { total: null, shown: null, amounts: none, problem: "bad" };
  }
  const amounts = each.map((one) => (one === null ? null : amountText(one)));
  const sum = each.reduce<bigint>((all, one) => all + (one ?? 0n), 0n);
  if (draft.pricing === "per_line") {
    const complete = each.length > 0 && each.every((one) => one !== null);
    return { total: null, shown: complete ? sum : null, amounts, problem: null };
  }
  // A split is sent only when typed; it must then be complete and add up, also after ticks or the total changed.
  const split = typed.some(Boolean);
  const fits = !split || (total !== null && each.every((one) => one !== null) && sum === total);
  return { total: total === null ? null : amountText(total), shown: total, amounts: split && fits ? amounts : none,
    problem: fits ? null : "split" };
}

export const lineKey = (siteId: string, productId: string): string => `${siteId}|${productId}`;

/** One year from today, the end date included: 29 Dec 2026 to 28 Dec 2027. Both can be changed. */
export function newDraft(now = new Date()): Draft {
  const startsOn = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(now);
  const end = new Date(`${startsOn}T00:00:00Z`);
  end.setUTCFullYear(end.getUTCFullYear() + 1);
  end.setUTCDate(end.getUTCDate() - 1);
  return { client: null, startsOn, endsOn: end.toISOString().slice(0, 10), ticked: [], seen: {}, bought: "direct",
    distributor: null, id: crypto.randomUUID(), currency: CURRENCIES[0], pricing: "total", total: "", amounts: {},
    billedTo: null, names: {} };
}

/** A line a deal already has, by the names its page shows. */
export interface Kept { site_id: string; product_id: string; site_name: string; product_name: string }

/** The client with every line of the deal on it. A deal may hold a line at a site that was joined or archived since:
 *  it stays in the form, to be kept or unticked by the person, and is never dropped unseen. */
export function withKept(client: ClientPage, kept: Kept[] = []): ClientPage {
  const sites = [...client.sites];
  const products = [...client.products];
  for (const line of kept) {
    if (!sites.some((site) => site.id === line.site_id)) {
      sites.push({ id: line.site_id, name: line.site_name } as ClientPage["sites"][number]);
    }
    if (!products.some((one) => one.site_id === line.site_id && one.product_id === line.product_id)) {
      products.push({ id: "", site_id: line.site_id, product_id: line.product_id, product_name: line.product_name,
        bought: "not_set", distributor: null } as ClientPage["products"][number]);
    }
  }
  return { ...client, sites, products };
}

/** A proposed deal as the form holds it, to be changed and saved again. Terms it does not have yet keep the form's
 *  own defaults, and are seen before they are saved. */
export function dealDraft(deal: components["schemas"]["Deal"], client: ClientPage,
  names: Record<string, string>): Draft {
  const fresh = newDraft();
  const ticked = deal.lines.map((line) => lineKey(line.site_id, line.product_id));
  const amounts = deal.lines.map((line) => (line.amount === null ? null : cents(line.amount)));
  const total = deal.total === null ? null : cents(deal.total);
  // An equal share is not a split someone chose: left empty, it follows the total when lines change.
  const chosen = deal.pricing === "per_line"
    || (total !== null && splitTotal(total, amounts.length).some((share, n) => share !== amounts[n]));
  return { ...fresh, id: deal.id, client: { id: client.id, name: client.name } as Chosen,
    startsOn: deal.start_date ?? fresh.startsOn, endsOn: deal.end_date ?? fresh.endsOn,
    ticked, seen: Object.fromEntries(ticked.map((key) => [key, purchase(client, key)])),
    currency: deal.currency, pricing: deal.pricing === "per_line" ? "per_line" : "total", total: deal.total ?? "",
    amounts: chosen ? Object.fromEntries(ticked.map((key, n) => [key, deal.lines[n]!.amount ?? ""])) : {},
    billedTo: deal.billed_to_id, names };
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
