<script setup lang="ts">
// "Find a client" in Support Desk's top bar: the search box in a window, opened by the button or the C key.
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";

import type { Chosen } from "./client";
import ClientSearchBox from "./ClientSearchBox.vue";

const router = useRouter();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);

function choose(client: Pick<Chosen, "id">): void {
  dialog.value?.close();
  void router.push({ name: "desk-client", params: { id: client.id } });
}

function onKey(event: KeyboardEvent): void {
  if (event.code !== "KeyC" || event.repeat || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  const at = event.target instanceof Element ? event.target : null;
  if (at?.closest("input, textarea, select, [contenteditable], dialog") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  void dialog.value?.open();
}
onMounted(() => document.addEventListener("keydown", onKey));
onBeforeUnmount(() => document.removeEventListener("keydown", onKey));
</script>

<template>
  <button
    type="button"
    class="flex shrink-0 items-center gap-2 rounded-lg border border-field-outline px-3 py-1.5 font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
    aria-haspopup="dialog"
    aria-keyshortcuts="C"
    data-testid="find-client"
    @click="dialog?.open()"
  >
    <AppIcon name="search" />
    <span class="max-md:sr-only">{{ t("clientSearch.label") }}</span>
    <kbd
      aria-hidden="true"
      class="rounded border border-border px-1.5 font-body text-xs text-ink-muted max-md:hidden"
    >C</kbd>
  </button>
  <AppDialog
    ref="dialog"
    icon="search"
    :title="t('clientSearch.label')"
    :text="t('clientSearch.findText')"
  >
    <ClientSearchBox
      focus
      label-hidden
      can-add
      @added="choose"
      @choose="choose"
    />
    <template #buttons>
      <button
        type="button"
        class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="dialog?.close()"
      >
        {{ t("clientSearch.close") }}
      </button>
    </template>
  </AppDialog>
</template>
