<script setup lang="ts">
// Early release from the client page (CON-5a). Each contract with a line that waits is shown with the same bands and
// window as on its own page; the button on a product's row opens that window, except to answer a request.
import { reactive, ref, shallowReactive, watch, watchEffect } from "vue";

import { api } from "@/api/client";
import type { ContractPage } from "@/contracts/contract";
import ReleaseActions from "@/contracts/ReleaseActions.vue";
import { t } from "@/i18n";

export interface ReleaseButton { label: string; run: () => void }

const props = defineProps<{ waiting: { id: string; number: string }[] }>();
const emit = defineEmits<{
  /** By contract number: what a row that waits on it may do. */
  buttons: [buttons: ReadonlyMap<string, ReleaseButton>];
  covered: [];
}>();

// A contract stays here once shown: after its release no line waits, and what was done is still to be said.
const pages = reactive(new Map<string, ContractPage | null>());
const failed = ref(new Set<string>());
const shown = shallowReactive(new Map<string, InstanceType<typeof ReleaseActions>>());

function fail(id: string, on: boolean): void {
  const next = new Set(failed.value);
  if (on) next.add(id);
  else next.delete(id);
  failed.value = next;
}
async function read(id: string): Promise<ContractPage | null> {
  const { data } = await api.GET("/api/agreements/{agreement_id}/page", { params: { path: { agreement_id: id } } })
    .catch(() => ({ data: undefined }));
  fail(id, !data);
  if (data) pages.set(id, data);
  return data ?? null;
}
watch(() => props.waiting.map((one) => one.id).join(" "), () => {
  for (const { id } of props.waiting) if (!pages.has(id)) pages.set(id, null);
  for (const id of pages.keys()) void read(id);
}, { immediate: true });

async function after(id: string): Promise<ContractPage | null> {
  const now = await read(id);
  emit("covered"); // whatever the answer, the rows are read again
  return now;
}
const keep = (id: string, form: unknown) => {
  if (form) shown.set(id, form as InstanceType<typeof ReleaseActions>);
  else shown.delete(id);
};
watchEffect(() => {
  const buttons = new Map<string, ReleaseButton>();
  for (const [id, form] of shown) {
    const page = pages.get(id);
    // Never "Answer" from a row: a request names its own lines, which need not be the row's. Its band offers it.
    if (page && form.action && form.action.mode !== "answer" && !failed.value.has(id)) {
      buttons.set(page.number, { label: form.action.label, run: () => void form.open() });
    }
  }
  emit("buttons", buttons);
});
</script>

<template>
  <div class="grid gap-4 empty:hidden">
    <template
      v-for="[id, page] in pages"
      :key="id"
    >
      <ReleaseActions
        v-if="page"
        :ref="(form) => keep(id, form)"
        numbered
        :contract="page"
        :refresh="() => after(id)"
        @unread="fail(id, true)"
      />
      <div
        v-if="failed.has(id)"
        class="flex flex-wrap items-center gap-2 text-sm text-ink-muted"
      >
        <p>{{ t("release.unread") }}</p>
        <button
          type="button"
          class="btn btn-link"
          @click="read(id)"
        >
          {{ t("release.again") }}
        </button>
      </div>
    </template>
  </div>
</template>
