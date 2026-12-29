// One client as a page shows it: read it, take in what changes answer with, and read it again when answers that were on
// their way together leave it unsure. The client page and the distributor page share it.
import { onBeforeUnmount, ref, watch } from "vue";

import { api } from "@/api/client";

import { isNewest, outcome, settled, track } from "./change";
import type { ClientPage } from "./client";
import type { Said } from "./form";

export function useClientPage(id: () => string) {
  const client = ref<ClientPage | null>(null);
  const state = ref<"loading" | "ready" | "missing" | "error">("loading");
  const said = ref<Said | null>(null); // what was just changed

  // The question on its way. Another client, "Try again" or leaving the page drops it.
  let asked: AbortController | null = null;
  onBeforeUnmount(() => {
    asked?.abort();
    asked = null;
  });

  async function load(id: string): Promise<void> {
    asked?.abort();
    const mine = (asked = new AbortController());
    state.value = "loading";
    client.value = null;
    said.value = null;
    outdated.value = false;
    const params = { path: { client_id: id } };
    let data: ClientPage | undefined;
    let status = 0;
    try {
      const answer = await track(api.GET("/api/clients/{client_id}", { params, signal: mine.signal }), mine.signal);
      data = answer.data;
      status = answer.response.status;
    } catch {
      // No answer: shown as an error below.
    }
    if (asked !== mine) return;
    client.value = data ?? null;
    state.value = data ? "ready" : status === 404 ? "missing" : "error";
    unsure = false;
    if (data) show(data); // a change made just before may still be on its way
    // For "Opened last". Nothing on the page depends on it.
    if (data) api.POST("/api/clients/{client_id}/opened", { params }).catch(() => undefined);
  }

  let unsure = false; // the client on the page came together with other answers and may lack one of their changes
  const outdated = ref(false); // and it could not be read again
  const reading = new Map<string, Promise<void>>();

  /** A change was saved or read again. Of answers that were on their way together only the first is shown; when all are here,
   * the client is read once more. */
  function show(now: ClientPage): void {
    if (client.value?.id !== now.id) return;
    const newest = isNewest(now);
    if (newest || !unsure) client.value = now;
    unsure = !newest;
    if (newest) outdated.value = false;
    else void readAgain(now.id);
  }

  /** Also when it is being read already: the answer is then that of the read on its way. */
  function readAgain(id: string): Promise<void> {
    const going = reading.get(id) ?? read(id).finally(() => reading.delete(id));
    reading.set(id, going);
    return going;
  }

  async function read(id: string): Promise<void> {
    outdated.value = false;
    let now: ClientPage | null = null;
    do {
      await settled();
      if (client.value?.id !== id) break;
      const again = await outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: id } } }));
      now = "client" in again ? again.client : null;
    } while (now && !isNewest(now));
    if (client.value?.id !== id) return;
    if (now) show(now);
    else outdated.value = unsure;
  }

  watch(id, (now) => now && void load(now), { immediate: true });

  return { client, state, said, outdated, load, show, readAgain };
}
