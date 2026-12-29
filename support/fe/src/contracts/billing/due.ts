// What can be asked for on the contract on the screen (BIL-1b). Read again when the contract changes.
import { ref, watch } from "vue";

import { api } from "@/api/client";

import type { BillingDue } from "./billing";

/** `wanted` gives the contract and a stamp of its version, or null where nothing can be asked. */
export function useDue(wanted: () => { id: string; stamp: string } | null) {
  const due = ref<BillingDue | null>(null);
  const failed = ref(false);
  let asked = 0;

  async function read(): Promise<void> {
    const mine = ++asked;
    const contract = wanted();
    failed.value = false;
    if (!contract) {
      due.value = null;
      return;
    }
    const { data } = await api.GET("/api/billing/contracts/{agreement_id}",
      { params: { path: { agreement_id: contract.id } } }).catch(() => ({ data: undefined }));
    if (mine !== asked) return;
    due.value = data ?? null;
    failed.value = !data;
  }
  watch(() => wanted()?.stamp, () => {
    due.value = null;
    void read();
  }, { immediate: true });

  return { due, failed, read };
}
