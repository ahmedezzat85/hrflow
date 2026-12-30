// Notices to staff (TKT-7): the number on the bell, shared by the bell, the Notifications page and the ticket page.
import { ref } from "vue";

import { api, BACKGROUND } from "@/api/client";

/** Within a minute, as the plan asks. */
export const REFRESH_MS = 30_000;

export const unread = ref(0);

/** The bell asking by itself: never counts as something the person did. It keeps its number when it fails. */
export async function countAgain(): Promise<void> {
  const answer = await api.POST("/api/desk/notices/count", { headers: BACKGROUND }).catch(() => null);
  if (answer?.data) unread.value = answer.data.unread;
}

/** The person is looking at this ticket: what they were told about it is read. */
export async function readTicket(ticketId: string): Promise<void> {
  const answer = await api.POST("/api/desk/notices/read", { body: { ticket_id: ticketId } }).catch(() => null);
  if (answer?.data) unread.value = answer.data.unread;
}
