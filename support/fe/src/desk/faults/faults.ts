// Incident reports and shared faults (OPS-3): the backend's types, its refusals in words, and the texts that are
// copied for a client.
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";

import { moment } from "../ticket/ticket";

export type ReportPage = components["schemas"]["ReportPage"];
export type FaultRow = components["schemas"]["FaultRow"];
export type FaultPage = components["schemas"]["FaultPage"];
export type FaultChoices = components["schemas"]["FaultChoices"];
export type Changed = components["schemas"]["ChangedByOther"];

const REFUSED: Record<string, TextKey> = {
  "names a client": "faults.refused.names",
  "fixed before it started": "faults.refused.times",
  "time is later than now": "ticket.laterThanNow",
  "ticket takes no report": "faults.refused.noReport",
  "ticket is closed": "ticketLife.refused.closed",
  "client is archived": "ticket.archived",
  "in another shared fault": "faults.refused.another",
  "person may not work tickets": "ticketLife.refused.notAWorker",
};

export type Answer<T> = { data: T } | { changed: Changed } | { problem: string };

/** One write: what it answered, who saved first, or why not in words. */
export async function write<T>(
  call: () => Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<Answer<T>> {
  try {
    const { data, error, response } = await call();
    if (data !== undefined) return { data };
    if (response.status === 409) return { changed: error as Changed };
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    return { problem: t(REFUSED[detail] ?? "faults.refused.failed") };
  } catch {
    return { problem: t("faults.refused.failed") };
  }
}

/** A moment as a `datetime-local` field holds it. */
export function local(iso: string | null | undefined): string {
  if (!iso) return "";
  const at = new Date(iso);
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

const part = (label: TextKey, text: string): string => (text.trim() ? `${t(label)}\n${text.trim()}` : "");

/** The report of one ticket, as its client gets it. */
export function reportText(report: ReportPage): string {
  return [
    `${t("faults.report.copyTitle", { number: report.number })}\n${report.title}`,
    [t("faults.report.copyStarted", { at: moment(report.started_at) }),
      report.fixed_at ? t("faults.report.copyFixed", { at: moment(report.fixed_at) }) : ""]
      .filter(Boolean).join("\n"),
    part("faults.report.impact", report.impact),
    part("faults.report.timeline", report.timeline),
    part("faults.report.cause", report.cause),
    part("faults.report.fix", report.fix),
    part("faults.report.followUp", report.follow_up),
  ].filter(Boolean).join("\n\n");
}

/** The one cause report of a shared fault, for its clients: no ticket, client or person in it. */
export function causeText(fault: FaultPage): string {
  return [
    `${t("faults.cause.copyTitle")}\n${fault.title}`,
    part("faults.cause.summary", fault.summary),
    part("faults.cause.why", fault.cause),
    part("faults.report.fix", fault.fix),
    part("faults.cause.actions", fault.actions),
  ].filter(Boolean).join("\n\n");
}
