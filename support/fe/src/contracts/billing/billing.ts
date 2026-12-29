// Asking Finance for an invoice (BIL-1b, BIL-2b): what the screens share.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { dateText } from "../contract";

export type BillingDue = components["schemas"]["BillingDue"];
export type BillingRow = components["schemas"]["BillingRow"];

/** The contract an invoice is asked for. */
export interface Target {
  id: string;
  number: string;
  client: string;
}

export type RefusedRequest = components["schemas"]["RefusedRequest"];

/** The contract and its refused request. */
export interface RefusedTarget extends Target {
  requestId: string;
}

/** Why the server refused (billing.py). */
export function refusedReason(detail: string): string {
  if (detail === "nothing to invoice") return t("billing.ask.nothing");
  if (detail === "payer cannot be chosen") return t("billing.ask.payerArchived");
  if (detail === "already sent again") return t("billing.again.already");
  if (detail === "wrong status") return t("dealStep.statusChanged");
  return t("dealStep.failed");
}

/** "today", or the date: the server's days are Cairo's. */
export function sinceText(day: string, now: Date = new Date()): string {
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(now);
  return t("billing.waitingSince", { since: day === today ? t("billing.today") : dateText(day) });
}
