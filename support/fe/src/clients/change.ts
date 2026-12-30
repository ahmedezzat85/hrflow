// Saving a change to a client. Each names the version the person saw; the API refuses it when someone saved after that.
import { nextTick, onBeforeUnmount, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import type { ClientPage } from "./client";

export type SavedByOther = components["schemas"]["ChangedByOther"];
/** `client`: saved, and as it is now. `other`: someone else was first. `problem`: why it was not saved. */
export type Outcome = { client: ClientPage } | { other: SavedByOther } | { problem: string };

export interface Answer { data?: ClientPage; error?: unknown; response: Response }

// Which questions were on their way together. Their answers may arrive in any order, and the server may handle them in
// another one, so nothing in them says which is the newest: a site or contact change does not raise the client's version.
const running = new Set<{ together: boolean }>();
let quiet: (() => void)[] = [];
const alone = new WeakSet<ClientPage>();
/** No other question was on its way with this one, so it is newer than every answer before it. */
export const isNewest = (client: ClientPage): boolean => alone.has(client);
/** Resolves when no question is on its way. */
export const settled = (): Promise<void> => (running.size === 0 ? Promise.resolve() : new Promise((done) => quiet.push(done)));

/** Every question about a client goes through here. With `signal`: a dropped question counts no more. */
export async function track(asked: Promise<Answer>, signal?: AbortSignal): Promise<Answer> {
  const mine = { together: running.size > 0 };
  for (const one of running) one.together = true;
  running.add(mine);
  const ends = () => {
    running.delete(mine);
    if (running.size > 0) return;
    for (const done of quiet) done();
    quiet = [];
  };
  signal?.addEventListener("abort", ends);
  try {
    const answer = await asked;
    if (answer.data && !mine.together) alone.add(answer.data);
    return answer;
  } finally {
    ends();
  }
}

// Why a client, site, contact or product line was refused (Refused in be/app/clients/guard.py).
const REASONS: Record<string, () => string> = {
  "client was moved": () => t("client.wasMoved"),
  "phone is needed": () => t("client.phoneNeeded"),
  "unknown time zone": () => t("client.timeZoneUnknown"),
  "site name is used": () => t("client.siteNameUsed"),
  "last site": () => t("client.lastSite"),
  "unknown site": () => t("client.siteUnknown"),
  "product cannot be chosen": () => t("client.productNotChoice"),
  "product is at this site": () => t("client.productTwice"),
  "distributor is needed": () => t("client.distributorNeeded"),
  "own distributor": () => t("client.ownDistributor"),
  "distributor cannot be chosen": () => t("client.distributorNotChoice"),
  "cover or contract stands": () => t("client.coverStands"),
  "line has cover": () => t("client.lineHasCover"),
  "system is recorded": () => t("client.systemStays"),
  "line has system": () => t("client.lineHasSystem"),
  "line has ticket": () => t("client.lineHasTicket"),
  "client has open tickets": () => t("client.hasOpenTickets"),
};

/** `nameNeeded`: what to say when the name is empty. A reason that is not known here gets words that fit any. */
export async function outcome(asked: Promise<Answer>, nameNeeded = t("client.nameNeeded")): Promise<Outcome> {
  try {
    const { data, error, response } = await track(asked);
    if (data) return { client: data };
    if (response.status === 409) return { other: error as SavedByOther };
    if (response.status === 422) {
      const why = (error as { detail?: unknown } | undefined)?.detail;
      if (why === "name is needed") return { problem: nameNeeded };
      return { problem: (typeof why === "string" && REASONS[why]?.()) || t("client.refused") };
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
