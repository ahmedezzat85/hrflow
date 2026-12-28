// Saving a change to a client. Each names the version the person saw; the API refuses it when someone saved after that.
import { nextTick, onBeforeUnmount, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import type { ClientPage } from "./client";

export type SavedByOther = components["schemas"]["ChangedByOther"];
/** `client`: saved, and as it is now. `other`: someone else was first. `problem`: why it was not saved. */
export type Outcome = { client: ClientPage } | { other: SavedByOther } | { problem: string };

interface Answer { data?: ClientPage; error?: unknown; response: Response }

// When each answer was asked for. A site or contact change does not raise the version of the client, so this tells the page
// whether an answer may be older than what it shows.
const askedAt = new WeakMap<ClientPage, number>();
let asks = 0;
export const askNow = (): number => (asks += 1);
export const whenAsked = (client: ClientPage): number => askedAt.get(client) ?? 0;

// Why a site or contact was refused (Refused in be/app/clients/records.py).
const REASONS: Record<string, () => string> = {
  "phone is needed": () => t("client.phoneNeeded"),
  "unknown time zone": () => t("client.timeZoneUnknown"),
  "site name is used": () => t("client.siteNameUsed"),
  "last site": () => t("client.lastSite"),
  "unknown site": () => t("client.siteUnknown"),
};

/** `nameNeeded`: what to say when the name is empty. */
export async function outcome(asked: Promise<Answer>, nameNeeded = t("client.nameNeeded")): Promise<Outcome> {
  const at = askNow();
  try {
    const { data, error, response } = await asked;
    if (data) {
      askedAt.set(data, at);
      return { client: data };
    }
    if (response.status === 409) return { other: error as SavedByOther };
    if (response.status === 422) {
      const why = (error as { detail?: unknown } | undefined)?.detail;
      return { problem: (typeof why === "string" && REASONS[why]?.()) || nameNeeded };
    }
    if (response.status === 403) return { problem: t("client.notAllowed") };
    if (response.status === 404) return { problem: t("client.gone") };
  } catch {
    // No answer: the same as an error of the server.
  }
  return { problem: t("client.failed") };
}

/** A change with one press, such as archiving. When someone was first, the page shows what they saved and the person
 * decides again, unless they did the same. */
export function useAction(changed: (client: ClientPage) => void) {
  const busy = ref(false);
  const problem = ref("");
  let gone = false;
  onBeforeUnmount(() => (gone = true));

  /** `isDone`: the client is as the person wants it. True: it is. */
  async function run(clientId: string, send: () => Promise<Answer>, isDone: (client: ClientPage) => boolean): Promise<boolean> {
    if (busy.value) return false;
    busy.value = true;
    problem.value = "";
    let done = await outcome(send());
    let why = "problem" in done ? done.problem : "";
    if ("other" in done) {
      done = await outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: clientId } } }));
      if (!("client" in done)) why = t("client.failed");
      else if (!isDone(done.client)) why = t("client.changedMeanwhile");
    }
    if (gone) return false;
    busy.value = false;
    problem.value = why;
    if ("client" in done) changed(done.client);
    await nextTick();
    return !why;
  }

  return { busy, problem, run };
}
