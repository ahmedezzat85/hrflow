// What the SLA screens share (CON-7): the API's types, and the words for times, days and refusals. The API counts
// whole minutes of support hours; people type and read hours.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type Sla = components["schemas"]["Sla"];
export type Policy = components["schemas"]["Policy"];
export type Hours = components["schemas"]["Hours"];

export const PRIORITIES = ["critical", "high", "normal"] as const;
/** Sunday first, as ISO day numbers (Monday is 1). */
export const WEEK = [7, 1, 2, 3, 4, 5, 6] as const;

export function duration(minutes: number): string {
  const hours = String(Math.floor(minutes / 60));
  const rest = String(minutes % 60);
  if (minutes < 60) return t("sla.minutes", { minutes: rest });
  return rest === "0" ? t("sla.hoursShort", { hours }) : t("sla.hoursMinutes", { hours, minutes: rest });
}

/** Typed hours as whole minutes, or null when it is not a time of one minute or more. */
export function minutesOf(typed: string): number | null {
  const text = typed.trim().replace(",", ".");
  if (!/^(\d+(\.\d*)?|\.\d+)$/.test(text)) return null;
  const minutes = Math.round(Number(text) * 60);
  return minutes >= 1 && minutes <= 1_000_000 ? minutes : null;
}

export const hoursTyped = (minutes: number) => String(Number((minutes / 60).toFixed(4)));

export const dayName = (day: number) => t(`sla.day.${day as 1}`);

/** "Sunday to Thursday" for days that follow each other, else each by name. */
export function daysText(days: readonly number[]): string {
  const at = days.map((day) => day % 7).sort((a, b) => a - b); // Sunday is 0
  const names = at.map((day) => dayName(day || 7));
  const inARow = at.length > 2 && at.every((day, i) => i === 0 || day === at[i - 1]! + 1);
  return inARow ? t("sla.daysTo", { from: names[0]!, to: names.at(-1)! }) : names.join(", ");
}

export const clock = (time: string) => time.slice(0, 5);
export const zoneName = (zone: string) => (zone.split("/").at(-1) ?? zone).replace(/_/g, " ");

export const usedBy = (count: number) =>
  (count === 1 ? t("sla.usedByOne") : t("sla.usedByMany", { count: String(count) }));

const REFUSALS = {
  "name is needed": "nameNeeded",
  "name is taken": "nameTaken",
  "first reply longer than solution": "replyTooLong",
  "reason is needed": "reasonNeeded",
  "policy is archived": "isArchived",
  "the default policy stays": "defaultStays",
  "support days are needed": "daysNeeded",
  "hours end before they start": "endBeforeStart",
} as const;

/** The words for a 422 or other refusal of a save. */
export function refusal(status: number, error: unknown): string {
  const { detail, priority } = (error ?? {}) as { detail?: unknown; priority?: string | null };
  if (status === 403) return t("sla.problem.notAllowed");
  if (status === 404) return t("sla.problem.gone");
  const known = typeof detail === "string" ? REFUSALS[detail as keyof typeof REFUSALS] : undefined;
  if (status !== 422 || !known) return t("sla.problem.failed");
  const named = PRIORITIES.find((one) => one === priority);
  return t(`sla.problem.${known}`, { priority: named ? t(`sla.priority.${named}`) : "" });
}
