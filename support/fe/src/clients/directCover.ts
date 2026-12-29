// Cloud and free cover without a contract (CON-13): what a manager can ask, and the server's refusals in words.
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type LineManage = components["schemas"]["LineManage"];
export type DirectRow = components["schemas"]["DirectRow"];
export type Mode = "confirm" | "refuse" | "give" | "change" | "end";

export interface Ask {
  mode: Mode;
  kind: "cloud" | "free";
  clientName: string;
  siteName: string;
  productName: string;
  /** To give cover: the line as the person sees it. */
  line?: { id: string; version: number; today: string };
  /** Every other step: the cover as the person sees it. `today` at its site is not sent with the waiting list. */
  cover?: { id: string; version: number; start_date: string; end_date: string | null };
  today?: string;
  /** "Confirm or refuse" on the client page: the confirm window also offers Refuse. */
  mayRefuse?: boolean;
}

export interface Typed { id: string; start: string; end: string; why: string; checked: string }

export const dayBefore = (iso: string): string => new Date(Date.parse(`${iso}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10);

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

/** `stale`: what is on the screen is no longer what is stored, so it has to be read again. */
export function refusal(status: number, why: unknown, mode: Mode): { text: string; stale: boolean } {
  if (status === 409 || why === "wrong status" || why === "cover has ended" || why === "already saved otherwise") {
    return { text: t("direct.stale"), stale: true };
  }
  if (why === "line is archived" || status === 404) return { text: t("direct.archived"), stale: true };
  if (why === "already covered") return { text: t("direct.clash"), stale: false };
  if (why === "days already covered") return { text: t("direct.covered"), stale: false };
  if (why === "reason is needed") return { text: t("direct.needsWhy"), stale: false };
  if (why === "dates") return { text: t(mode === "end" ? "direct.endDates" : "direct.dates"), stale: false };
  return { text: t("direct.failed"), stale: false };
}
