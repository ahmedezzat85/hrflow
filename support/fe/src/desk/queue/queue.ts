// What the ticket list shows: the backend's types, its columns and the words and colours of its pills.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type TicketQueue = components["schemas"]["TicketQueue"];
export type QueueRow = components["schemas"]["QueueRow"];
export type QueueAsk = components["schemas"]["QueueAsk"];
export type Tab = NonNullable<QueueAsk["tab"]>;
export type Sort = NonNullable<QueueAsk["sort"]>;
export type Priority = NonNullable<QueueAsk["priority"]>;

export const TABS: readonly Tab[] = ["mine", "unassigned", "waiting", "open", "done"];
export const PRIORITIES: readonly Priority[] = ["critical", "high", "normal"];
export const COLUMNS: readonly Sort[] = ["number", "title", "status", "priority", "owner", "cover", "start", "age"];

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

/** How long the ticket has been open or waiting: minutes, then hours, then days. */
export function age(since: string, now: number): string {
  const minutes = Math.max(0, Math.floor((now - Date.parse(since)) / 60_000));
  if (minutes < 60) return t("queue.age.minutes", { count: String(minutes) });
  if (minutes < 1440) return t("queue.age.hours", { count: String(Math.floor(minutes / 60)) });
  return t("queue.age.days", { count: String(Math.floor(minutes / 1440)) });
}
