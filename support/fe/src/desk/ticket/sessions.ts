// The sessions of a ticket and the version recorded from it (OPS-1, OPS-2): what the backend says and sending to it.
import { ref, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { TextKey } from "@/i18n";

import type { TicketPage } from "./ticket";

export type Sessions = components["schemas"]["TicketSessions"];
export type Session = components["schemas"]["TicketSession"];
export type VersionChoices = components["schemas"]["VersionChoices"];
export type VersionChange = components["schemas"]["VersionChange"];
export type Tool = Session["tool"];

export const TOOLS: Tool[] = ["remote_desktop", "screen_share", "phone_only"];

const REFUSED: Record<string, TextKey> = {
  "ticket is closed": "ticketLife.refused.closed",
  "not possible in this status": "ticketLife.refused.notNow",
  "work may not start": "session.refused.mayNotStart",
  "a session is already running": "session.refused.running",
  "a summary is needed": "session.refused.summary",
  "end is before start": "session.refused.endBeforeStart",
  "time is later than now": "session.refused.later",
  "time is too long ago": "session.refused.tooOld",
  "session already ended": "session.refused.ended",
  "upgrade is not higher": "session.refused.notHigher",
  "downgrade is not lower": "session.refused.notLower",
  "not a version of the product": "session.refused.version",
  "system is no longer in use": "session.refused.notInUse",
  "not a system of this ticket": "session.refused.system",
  "may not add a product to a client": "session.refused.mayNotAdd",
};

export type Answer = { sessions: Sessions } | { problem: TextKey };

/** One call that answers with the ticket's sessions as they stand then. */
export async function answered(
  call: Promise<{ data?: Sessions; error?: unknown; response: Response }>,
): Promise<Answer> {
  try {
    const { data, error, response } = await call;
    if (data) return { sessions: data };
    if (response.status === 409) return { problem: "session.refused.changed" };
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    return { problem: REFUSED[detail] ?? "ticketLife.refused.failed" };
  } catch {
    return { problem: "ticketLife.refused.failed" };
  }
}

/** The sessions of the ticket on screen, read again when the ticket changes. */
export function useTicketSessions(ticket: () => TicketPage | null) {
  const sessions = ref<Sessions | null>(null);
  /** The server's clock minus this one, so a wrong clock here does not change the timer. */
  const apart = ref(0);

  function take(found: Sessions): void {
    sessions.value = found;
    apart.value = new Date(found.now).getTime() - Date.now();
  }
  async function load(): Promise<void> {
    const id = ticket()?.id;
    if (!id) return;
    try {
      const { data } = await api.GET("/api/desk/tickets/{ticket_id}/sessions", { params: { path: { ticket_id: id } } });
      if (data && id === ticket()?.id) take(data);
    } catch {
      // The page stays as it was.
    }
  }
  watch(() => ticket()?.id, () => (sessions.value = null));
  watch(() => [ticket()?.id, ticket()?.version], () => void load(), { immediate: true });
  return { sessions, apart, take, load };
}

/** "2 h 55 min" */
export function spent(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
}

/** "02:40:12" */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return [whole / 3600, (whole / 60) % 60, whole % 60]
    .map((part) => String(Math.floor(part)).padStart(2, "0")).join(":");
}

/** A moment as a datetime-local field holds it: the reader's own time. */
export const local = (iso: string | number): string =>
  new Date(iso).toLocaleString("sv-SE").slice(0, 16).replace(" ", "T");
