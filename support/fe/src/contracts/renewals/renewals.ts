// The Renewals list (CON-6): how a row is put in words. What is on the list is the backend's to decide.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { dateText } from "../contract";

export type RenewalList = components["schemas"]["RenewalList"];
export type RenewalRow = components["schemas"]["RenewalRow"];
export type RenewalLine = components["schemas"]["RenewalLine"];
export const TABS = ["yearly", "free_year", "cloud_free"] as const;
export type Tab = (typeof TABS)[number];

export const unique = <T>(values: T[]): T[] => [...new Set(values)];

/** The lines "Not renewing" can still take off: none that is booked in a renewal. */
export const open = (row: RenewalRow): RenewalLine[] => row.lines.filter((line) => !line.renewal);

/** "19 days", "Ends today", "Ended 27 days ago". Lines of one row may differ: the first one ends first. */
export function leftText(lines: RenewalLine[]): string {
  const first = lines[0]!.days_left;
  const ended = lines.filter((line) => line.days_left < 0).length;
  if (ended && ended < lines.length) return t("renewals.someEnded");
  if (first === 0) return t("renewals.today");
  if (first < 0) {
    if (unique(lines.map((line) => line.days_left)).length > 1) return t("renewals.ended");
    return first === -1 ? t("renewals.endedDay") : t("renewals.endedDays", { n: String(-first) });
  }
  return first === 1 ? t("renewals.day") : t("renewals.days", { n: String(first) });
}

/** "15 January 2027", or "9 December 2026 to 20 December 2026" when the lines differ. */
export function endsText(lines: RenewalLine[]): string {
  const ends = unique(lines.map((line) => line.ends_on)).sort();
  const first = dateText(ends[0]!, "long");
  return ends.length === 1 ? first : t("contractPage.dates", { start: first, end: dateText(ends.at(-1)!, "long") });
}

/** Where a line is: the site it counts at today, and the one it was made at when sites were joined. */
export function siteText(line: RenewalLine): string {
  return line.original_site_id === line.site_id ? line.site_name
    : t("renewals.joined", { site: line.site_name, was: line.original_site_name });
}

/** Grace counts from the day after the cover ends: a line that has not ended is not in grace yet, it only has it. */
export function graceText(row: RenewalRow): string {
  const said = (lines: RenewalLine[], one: "grace" | "graceAhead"): string => {
    const until = lines.map((line) => line.grace_until).filter((day): day is string => !!day).sort();
    if (!until.length) return "";
    const date = dateText(until[0]!, "long");
    if (row.lines.length === 1) return t(`renewals.${one}`, { date });
    return until.length === 1 ? t(`renewals.${one}One`, { date })
      : t(`renewals.${one}Some`, { n: String(until.length), date });
  };
  return [said(row.lines.filter((line) => line.days_left < 0), "grace"),
    said(row.lines.filter((line) => line.days_left >= 0), "graceAhead")].filter(Boolean).join(" · ");
}
