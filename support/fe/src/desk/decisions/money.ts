/** What the window of a money decision is opened with. */
export interface MoneyAsk {
  mode: "ask" | "decide" | "release" | "waive" | "reversal";
  ticketId: string;
  number: string;
  client?: string | null;
  offerId?: string;
  chargeId?: string;
  requestId?: string;
  amount?: string | null;
  currency?: string | null;
  by?: string | null;
  why?: string | null;
  owes?: string | null;
  trusted?: boolean;
  worked?: number; // seconds recorded on the ticket
}
