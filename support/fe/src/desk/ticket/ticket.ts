// What the ticket screens share: the backend's types, and the words for its cover answer.
import type { components } from "@/api/schema";
import { shownCover, type LineCover, type Shown } from "@/clients/cover";
import { t } from "@/i18n";

export type TicketForm = components["schemas"]["TicketForm"];
export type TicketPage = components["schemas"]["TicketPage"];
export type TicketCover = components["schemas"]["TicketCover"];
export type NewTicketBody = components["schemas"]["NewTicket"];
export type CameBy = NewTicketBody["came_by"];
export type WorkKind = NewTicketBody["work_kind"];
export type Priority = NewTicketBody["priority"];

export const shown = (cover: TicketCover): Shown =>
  cover.reason_code === "product_unknown"
    ? { label: t("cover.toConfirm"), detail: t("ticket.productUnknown"), tone: "warning", icon: "clock" }
    : shownCover(cover as unknown as LineCover);

/** "May work start?" (proposal A). Information only: nothing is switched off by it. */
export function mayStart(cover: TicketCover, priority: string): "yes" | "critical" | "price" {
  if (cover.result !== "not_covered") return "yes";
  return priority === "critical" ? "critical" : "price";
}

export function why(cover: TicketCover, priority: string): string {
  if (cover.reason_code === "product_unknown") return t("ticket.productUnknown");
  if (cover.result === "to_confirm") return t("ticket.whyToConfirm");
  if (cover.result === "covered") return t("ticket.whyCovered");
  return t(priority === "critical" ? "ticket.whyCritical" : "ticket.whyPrice");
}

export const TONES: Record<Shown["tone"], string> = {
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info",
};

/** A moment in the reader's own time: "Sat 26 December 2026, 22:40". */
export const moment = (iso: string): string =>
  new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "long", year: "numeric", hour: "2-digit",
    minute: "2-digit" }).format(new Date(iso));
