// Asking Finance to link a contract to an invoice it already has (BIL-3d): what the screens share.
import { api } from "@/api/client";
import type { components } from "@/api/schema";

import { sent } from "../dealSteps";

export type ToLink = components["schemas"]["ToLink"];
/** `invoice_number` of billing.requested.v1. */
export const LONGEST_NUMBER = 50;

export const sendableNumber = (number: string | null) =>
  !!number?.trim() && number.trim().length <= LONGEST_NUMBER;

/** One request for each group of lines, all of one contract. The ids are the browser's: a repeat asks nothing twice. */
export function askToLink(agreementId: string, version: number,
  requests: components["schemas"]["LinkOne"][]) {
  return sent(api.POST("/api/billing/contracts/{agreement_id}/link",
    { params: { path: { agreement_id: agreementId } }, body: { version, requests } }));
}
