// The cover of the client on the page, read again whenever its product lines change.
import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";

import { api } from "@/api/client";

import type { ClientPage } from "./client";
import type { ClientCover, LineCover } from "./cover";

export function useCover(client: Ref<ClientPage | null>, changed: () => void) {
  const cover = ref<ClientCover | null>(null);
  const state = ref<"loading" | "ready" | "error">("loading");
  const lines = computed(() => new Map<string, LineCover>((cover.value?.lines ?? []).map((line) => [line.line_id, line])));
  let asked: AbortController | null = null;

  async function read(): Promise<void> {
    asked?.abort();
    const id = client.value?.id;
    if (!id) return;
    const mine = (asked = new AbortController());
    state.value = "loading";
    cover.value = null; // the answer from before the change is not shown while the new one is read
    let data: ClientCover | undefined;
    try {
      data = (await api.GET("/api/contracts/clients/{client_id}/cover",
        { params: { path: { client_id: id } }, signal: mine.signal })).data;
    } catch {
      // No answer: shown as an error.
    }
    if (asked !== mine) return;
    cover.value = data ?? null;
    state.value = data ? "ready" : "error";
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

  return { cover, lines, state, read };
}
