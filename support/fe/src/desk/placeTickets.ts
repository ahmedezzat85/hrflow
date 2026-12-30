// The tickets listed on a client's page and in a site's pane (TKT-8): the backend's type and the words for a status.
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";

export type PlaceTicket = components["schemas"]["PlaceTicket"];

export const isDone = (ticket: PlaceTicket): boolean => ticket.status === "resolved" || ticket.status === "closed";

export function statusText(ticket: PlaceTicket): string {
  if (ticket.status === "closed" && ticket.close_reason === "solved") return t("placeTickets.solved");
  return t(`ticket.status.${ticket.status}` as TextKey);
}
