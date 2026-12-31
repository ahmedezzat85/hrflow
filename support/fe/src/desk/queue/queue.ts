// What the ticket list shows: the backend's types, its columns and the words and colours of its pills.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { moment, span } from "../deadline";

export type TicketQueue = components["schemas"]["TicketQueue"];
export type QueueRow = components["schemas"]["QueueRow"];
export type QueueAsk = components["schemas"]["QueueAsk"];
export type Tab = NonNullable<QueueAsk["tab"]>;
export type Sort = NonNullable<QueueAsk["sort"]>;
export type Priority = NonNullable<QueueAsk["priority"]>;

export const TABS: readonly Tab[] = ["mine", "unassigned", "waiting", "open", "overdue", "done"];
export const PRIORITIES: readonly Priority[] = ["critical", "high", "normal"];
export const COLUMNS: readonly Sort[] = ["number", "title", "status", "priority", "owner", "cover", "start", "due"];

const BLUE = "bg-info-soft text-info";
const AMBER = "bg-warning-soft text-warning";
const RED = "bg-danger-soft text-danger";
const GREEN = "bg-success-soft text-success";
const GREY = "bg-fv-canvas text-ink-muted";

export interface Pill {
  text: string;
  tone: string;
}

export function statusPill(row: QueueRow): Pill {
  if (row.status === "waiting" && row.wait_reason) return { text: t(`queue.waiting.${row.wait_reason}`), tone: AMBER };
  const tone = row.status === "waiting" ? AMBER : row.status === "resolved" ? GREEN : row.status === "closed" ? GREY : BLUE;
  return { text: t(`ticket.status.${row.status}`), tone };
}

export const priorityPill = (row: QueueRow): Pill => ({
  text: t(`ticket.priorities.${row.priority}`),
  tone: { critical: RED, high: AMBER, normal: GREY }[row.priority],
});

export const coverPill = (row: QueueRow): Pill => ({
  text: t(`queue.cover.${row.cover}`),
  tone: { covered: GREEN, to_confirm: AMBER, not_covered: RED }[row.cover],
});

export const startPill = (row: QueueRow): Pill =>
  row.may_start ? { text: t("ticket.yes"), tone: GREEN } : { text: t("ticket.notYet"), tone: AMBER };

/** "Paid?" (PAY-1), of work no contract covers. No amounts in the list. */
export const paidPill = (paid: NonNullable<QueueRow["paid"]>): Pill => ({
  text: t(`queue.paid.${paid}`),
  tone: { not_priced: AMBER, price_sent: AMBER, unpaid: AMBER, paid: GREEN }[paid],
});

const SOON = 120; // minutes: a deadline this close is shown as the time left, a later one as when it is

/** The "Due" column: the deadline that comes first, or why there is none, and the clock it belongs to. */
export function duePill(row: QueueRow, now: number): Pill & { note: string } {
  const { state, clock, due_at: at, minutes } = row.due;
  const note = clock ? t(`deadline.clocks.${clock}`) : "";
  if (state === "late") return { text: t("deadline.late", { time: span(minutes!) }), tone: RED, note };
  if (state === "near") return { text: t("deadline.left", { time: span(minutes!) }), tone: AMBER, note };
  if (state === "due") {
    const text = minutes! < SOON ? t("deadline.left", { time: span(minutes!) }) : moment(at!, now);
    return { text, tone: BLUE, note };
  }
  if (state === "paused") {
    return { text: t("deadline.paused"), tone: GREY, note: row.wait_reason ? t(`deadline.waitingFor.${row.wait_reason}`) : note };
  }
  if (state === "not_started") return { text: t("deadline.notStarted"), tone: GREY, note: t("deadline.noWorkShort") };
  if (state === "met") return { text: t("deadline.met"), tone: GREEN, note };
  if (state === "missed") return { text: t("deadline.missed"), tone: RED, note };
  return { text: "—", tone: GREY, note: "" };
}
