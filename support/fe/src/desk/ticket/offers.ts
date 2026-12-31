// The price of work no contract covers (PAY-1): what the backend says about a ticket's prices and sending to it.
import { ref, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { TextKey } from "@/i18n";

import type { TicketPage } from "./ticket";

export type Offers = components["schemas"]["TicketOffers"];
export type Offer = components["schemas"]["Offer"];
export type NewOffer = components["schemas"]["NewOffer"];
export type OfferAnswer = components["schemas"]["OfferAnswer"];
export type Charge = components["schemas"]["TicketCharge"];
export type Kind = Offer["kind"];
export const KINDS: Kind[] = ["hours", "fixed", "annual"];

const REFUSED: Record<string, TextKey> = {
  "not possible in this status": "ticketLife.refused.notNow",
  "product is needed": "price.refused.product",
  "the ticket is covered": "price.refused.covered",
  "a critical job is charged after the work": "price.refused.critical",
  "a price is already accepted": "price.refused.accepted",
  "no paid hours on this ticket": "price.refused.noHours",
  "hours do not fit": "price.refused.hours",
  "payer cannot be chosen": "price.refused.payer",
  "a message is needed": "price.refused.message",
  "the price was answered or replaced": "price.refused.replaced",
  "say who answered and how": "price.refused.who",
  "time is later than now": "session.refused.later",
  "already added": "price.refused.replaced",
  "price is needed": "price.refused.price",
  "amounts do not fit": "price.refused.price",
  "already covered": "price.refused.covered",
  "the offer was changed in contracts": "price.refused.changedInContracts",
  "a reason is needed": "money.refused.reason",
  "nothing is owed": "money.refused.nothing",
  "paid cannot be waived": "money.refused.paid",
  "no reversed payment to decide": "money.refused.reversal",
  "the work is not done yet": "money.refused.notDone",
  "changed meanwhile": "money.refused.changed",
};

export type Answer = { offers: Offers } | { problem: TextKey };

/** One call that answers with the ticket's prices as they stand then. */
export async function answered(call: Promise<{ data?: Offers; error?: unknown; response: Response }>): Promise<Answer> {
  try {
    const { data, error } = await call;
    if (data) return { offers: data };
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    return { problem: REFUSED[detail] ?? "ticketLife.refused.failed" };
  } catch {
    return { problem: "ticketLife.refused.failed" };
  }
}

/** The prices of the ticket on screen, read again when the ticket or `again` changes. */
export function useTicketOffers(ticket: () => TicketPage | null, again: () => number) {
  const offers = ref<Offers | null>(null);

  async function load(): Promise<void> {
    const id = ticket()?.id;
    if (!id) return;
    try {
      const { data } = await api.GET("/api/desk/tickets/{ticket_id}/offers", { params: { path: { ticket_id: id } } });
      if (data && id === ticket()?.id) offers.value = data;
    } catch {
      // The page stays as it was.
    }
  }
  watch(() => ticket()?.id, () => (offers.value = null));
  watch(() => [ticket()?.id, ticket()?.version, again()], () => void load(), { immediate: true });
  return { offers };
}

/** "EGP 4,500" */
export const money = (amount: string | number, currency: string): string =>
  `${currency} ${new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 }).format(Number(amount))}`;

/** The newest price of the ticket itself that still stands; more hours are asked beside it. */
export const standing = (found: Offers | null): Offer | null =>
  [...(found?.offers ?? [])].reverse().find((o) => !o.extra && o.current && (o.state === "sent" || o.state === "accepted")) ?? null;
