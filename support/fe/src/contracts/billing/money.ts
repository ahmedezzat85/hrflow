// How invoice and payment are written (BIL-3b). The server decides them (payments.py); the screens only name them.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { moneyText } from "../contract";

export type Money = components["schemas"]["Money"];
export type Bill = components["schemas"]["Bill"];
export type Payment = components["schemas"]["PaymentShown"];
export type Invoice = Money["invoice"];
export type PaymentState = Money["payment"];

export const INVOICE_CHIP: Record<Invoice, string> = {
  none: "border border-fv-line text-ink-muted",
  draft: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  sent: "bg-fv-area-green-bg text-fv-area-green-ink",
  void: "bg-fv-area-danger-bg text-fv-area-danger-ink",
};
export const PAYMENT_CHIP: Record<PaymentState, string> = {
  unpaid: "bg-fv-area-danger-bg text-fv-area-danger-ink",
  part_paid: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  paid: "bg-fv-area-green-bg text-fv-area-green-ink",
};

export const invoiceText = (state: Invoice) => t(`billing.invoiceState.${state}`);
export const paymentText = (state: PaymentState) => t(`billing.paymentState.${state}`);

/** What Finance still waits for: nothing where nothing is left, a dash where nothing is known. */
export function openText(amount: string | null, currency: string | null): string {
  if (amount === null || currency === null) return "—";
  return /[1-9]/.test(amount) ? moneyText(amount, currency) : t("billing.nothing");
}
