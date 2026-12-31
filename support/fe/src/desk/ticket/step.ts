// Sending one step or change of a ticket, with the ticket as it was read.
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { TextKey } from "@/i18n";

import type { TicketPage } from "./ticket";

export type StepBody = components["schemas"]["TicketStep"];
export type Changed = components["schemas"]["ChangedByOther"];
export type Choices = components["schemas"]["StepChoices"];

/** What may be typed; the rest of the body has a default in the backend. */
export type Step = Pick<StepBody, "step" | "version"> & Partial<StepBody>;

export type Answer =
  | { page: TicketPage }
  | { changed: Changed }
  | { problem: TextKey; detail: string };

/** A solved install or upgrade without a version record: "Before you close" opens. */
export const VERSION_NEEDED = "a version record is needed";

/** A solved critical ticket without its incident report: the same window opens. */
export const REPORT_NEEDED = "incident report is needed";

const REFUSED: Record<string, TextKey> = {
  [VERSION_NEEDED]: "beforeClose.versionText",
  "ticket is closed": "ticketLife.refused.closed",
  "not possible in this status": "ticketLife.refused.notNow",
  "person may not work tickets": "ticketLife.refused.notAWorker",
  "a note is needed": "ticketLife.refused.note",
  "product is needed": "ticketLife.refused.product",
  "bought through is needed": "ticketLife.refused.bought",
  "not a ticket of this client": "ticketLife.refused.otherClient",
  "ticket is a duplicate": "ticketLife.refused.isDuplicate",
  "client is archived": "ticket.archived",
  [REPORT_NEEDED]: "ticketLife.refused.report",
  "site is needed": "ticket.needSite",
  "may not change the client": "ticket.mayNotChange",
  "first contact is later than now": "ticket.laterThanNow",
  "first contact is too long ago": "ticket.tooOld",
};

export async function send(id: string, body: Step): Promise<Answer> {
  try {
    const { data, error, response } = await api.POST("/api/desk/tickets/{ticket_id}/steps", {
      params: { path: { ticket_id: id } }, body: body as StepBody });
    if (data) return { page: data };
    if (response.status === 409) return { changed: error as unknown as Changed };
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    return { detail, problem: REFUSED[detail] ?? "ticketLife.refused.failed" };
  } catch {
    return { detail: "", problem: "ticketLife.refused.failed" };
  }
}
