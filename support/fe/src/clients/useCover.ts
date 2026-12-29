// The cover of the client on the page, read again whenever its product lines change.
import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";

import { api } from "@/api/client";

import type { ClientPage } from "./client";
import type { ClientCover, LineCover } from "./cover";

// The page and its cover are read one after the other, and something may be saved in between. The answer says which
// versions it is of; when they are not the ones on the page, both are read again, a few times at most.
const TRIES = 3;
const stamp = (version: number, sites: { id: string; version: number }[],
  lines: { id: string; version: number; site_id: string; product_id: string }[]): string => JSON.stringify([version,
  sites.map((site) => [site.id, site.version].join()).sort(),
  lines.map((line) => [line.id, line.version, line.site_id, line.product_id].join()).sort()]);
const sameMoment = (cover: ClientCover, client: ClientPage): boolean =>
  stamp(cover.of.client_version, cover.of.sites, cover.of.lines) === stamp(client.version, client.sites, client.products);

export function useCover(client: Ref<ClientPage | null>, reload: (id: string) => Promise<void>, changed: () => void) {
  const cover = ref<ClientCover | null>(null);
  const state = ref<"loading" | "ready" | "error">("loading");
  const lines = computed(() => new Map<string, LineCover>((cover.value?.lines ?? []).map((line) => [line.line_id, line])));
  let asked: AbortController | null = null;
  // Reading both again is bounded across the reads it causes itself; a match, "Try again", a save or another client
  // starts anew.
  let tries = 0;
  let of = "";

  async function read(): Promise<void> {
    asked?.abort();
    const id = client.value?.id;
    if (!id) return;
    if (id !== of) tries = 0;
    of = id;
    const mine = (asked = new AbortController());
    state.value = "loading";
    cover.value = null; // the answer from before the change is not shown while the new one is read
    let data: ClientCover | undefined;
    for (;;) {
      try {
        data = (await api.GET("/api/contracts/clients/{client_id}/cover",
          { params: { path: { client_id: id } }, signal: mine.signal })).data;
      } catch {
        data = undefined; // No answer: shown as an error.
      }
      if (mine.signal.aborted || client.value?.id !== id) return;
      if (!data) break;
      if (sameMoment(data, client.value)) {
        tries = 0;
        break;
      }
      data = undefined;
      if (++tries >= TRIES) break;
      await reload(id); // a change on the page starts a new read, which drops this one
      if (mine.signal.aborted || client.value?.id !== id) return;
    }
    cover.value = data ?? null;
    state.value = data ? "ready" : "error";
  }

  /** Asked for by the person: "Try again", or cover they just saved. */
  function readAnew(): Promise<void> {
    tries = 0;
    return read();
  }

  // What the answer depends on: the client and its name (it may be billed itself), and each site (name, time zone) and
  // product line with its version.
  watch(() => (client.value
    ? JSON.stringify([client.value.id, client.value.name,
      ...client.value.sites.map((site) => [site.id, site.version]),
      ...client.value.products.map((line) => [line.id, line.version])])
    : ""), () => {
    changed();
    void read();
  });
  onBeforeUnmount(() => {
    asked?.abort();
    asked = null;
  });

  return { cover, lines, state, read: readAnew };
}
