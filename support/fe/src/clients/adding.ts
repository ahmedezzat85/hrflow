// Adding a client (CLI-3c), for the search box and the "New client" window.
import { onBeforeUnmount, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";

import { outcome, type Outcome } from "./change";

export type SimilarRow = components["schemas"]["SimilarRow"];

/** Adds a client. A repeated try for the same text sends the same id, so it never makes a second client, also when the
 *  first try was saved and only its answer was lost. */
export function useAdding(): (name: string, phone?: string) => Promise<Outcome> {
  let last = { text: "", id: "" };
  return async (name, phone = "") => {
    const text = JSON.stringify([name, phone]);
    if (last.text !== text) last = { text, id: crypto.randomUUID() };
    const done = await outcome(api.POST("/api/clients", { body: { id: last.id, name, phone } }));
    if ("client" in done) last = { text: "", id: "" };
    return done;
  };
}

/** Existing clients that look like the one being added. Only a hint: when it fails, nothing is shown. */
export function useSimilar() {
  const similar = ref<SimilarRow[]>([]);
  let asked: AbortController | null = null;

  function forget(): void {
    asked?.abort();
    asked = null;
    similar.value = [];
  }
  onBeforeUnmount(forget);

  /** The rows of the question before stay until the answer is here. */
  async function look(name: string, phone = ""): Promise<SimilarRow[] | null> {
    asked?.abort();
    const mine = (asked = new AbortController());
    let found: SimilarRow[] = [];
    try {
      found = (await api.POST("/api/clients/similar", { signal: mine.signal,
        body: { name, phone, name_ar: "", legal_name: "", tax_number: "" } })).data?.clients ?? [];
    } catch {
      // No hint.
    }
    return asked === mine ? found : null;
  }

  return { similar, look, forget };
}
