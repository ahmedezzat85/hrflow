// Cloud and free cover without a contract (CON-13): what a manager can ask, and the server's refusals in words.
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";

import { dateText } from "./products";

export type LineManage = components["schemas"]["LineManage"];
export type DirectRow = components["schemas"]["DirectRow"];
/** The cover as the server stored it: what a success says, never what is in the form. */
export type Stored = components["schemas"]["DirectCover"];
type Clash = components["schemas"]["Clash"];
export type Mode = "confirm" | "refuse" | "give" | "change" | "end";

export interface Ask {
  mode: Mode;
  kind: "cloud" | "free";
  clientName: string;
  siteName: string;
  productName: string;
  /** To give cover: the line as the person sees it. */
  /** `from`: the first day new cover can start, when other direct cover runs today. */
  line?: { id: string; version: number; today: string; from?: string };
  /** Every other step: the cover as the person sees it. `today` at its site is not sent with the waiting list. */
  cover?: { id: string; version: number; start_date: string; end_date: string | null };
  today?: string;
  /** Other direct cover already set on this line, which an end or a change of this one leaves standing. */
  others?: { start_date: string; end_date: string | null }[];
  /** "Confirm or refuse" on the client page: the confirm window also offers Refuse. */
  mayRefuse?: boolean;
}

export interface Typed { id: string; start: string; end: string; why: string; checked: string }

const shift = (iso: string, days: number): string =>
  new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10);
export const dayBefore = (iso: string): string => shift(iso, -1);
export const dayAfter = (iso: string): string => shift(iso, 1);

export function send(ask: Ask, typed: Typed) {
  const reason = typed.why.trim();
  const dates = { start_date: typed.start, end_date: typed.end || null };
  const path = { cover_id: ask.cover?.id ?? "" };
  const version = ask.cover?.version ?? 0;
  switch (ask.mode) {
    case "give":
      return api.POST("/api/contracts/direct-cover", { body: { ...dates, reason, id: typed.id, kind: ask.kind,
        line_id: ask.line!.id, version: ask.line!.version } });
    case "change":
      return api.PUT("/api/contracts/direct-cover/{cover_id}", { params: { path }, body: { ...dates, reason, version } });
    case "end":
      return api.POST("/api/contracts/direct-cover/{cover_id}/end", { params: { path }, body: { last_day: typed.end, reason, version } });
    case "confirm":
      return api.POST("/api/contracts/direct-cover/{cover_id}/confirm",
        { params: { path }, body: { start_date: typed.start, check_note: typed.checked, reason, version } });
    case "refuse":
      return api.POST("/api/contracts/direct-cover/{cover_id}/refuse", { params: { path }, body: { reason, version } });
  }
}

const KINDS: Record<string, TextKey> = { annual: "cover.annual", cloud: "cover.cloud", free: "cover.free",
  free_first_year: "cover.freeYear", grace: "cover.grace" };

/** "annual contract CT-1, 1 March 2027 to 28 February 2028": the cover in the way. */
function clashText(clash: Clash): string {
  const kind = KINDS[clash.kind];
  const what = clash.number ? t("cover.contract", { number: clash.number }) : kind ? t(kind) : clash.kind;
  const from = dateText(clash.start_date);
  return clash.end_date ? t("direct.clashDates", { what, from, to: dateText(clash.end_date) })
    : t("direct.clashNoEnd", { what, from });
}

/** `stale`: what is on the screen is no longer what is stored, so it has to be read again. */
export function refusal(status: number, why: unknown, mode: Mode, clashes: Clash[] = []): { text: string; stale: boolean } {
  if (status === 409 || why === "wrong status" || why === "cover has ended" || why === "already saved otherwise") {
    return { text: t("direct.stale"), stale: true };
  }
  if (why === "line is archived" || status === 404) return { text: t("direct.archived"), stale: true };
  // What is in the way may have been saved since the page was read: read it again, and keep what was typed.
  if (why === "already covered") {
    return { text: [t("direct.clash"), ...clashes.map(clashText), t("direct.clashThen")].join(" "), stale: true };
  }
  if (why === "days already covered") return { text: t("direct.covered"), stale: false };
  if (why === "reason is needed") return { text: t("direct.needsWhy"), stale: false };
  if (why === "dates") return { text: t(mode === "end" ? "direct.endDates" : "direct.dates"), stale: false };
  return { text: t("direct.failed"), stale: false };
}
