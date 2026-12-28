<script setup lang="ts">
// A window over the page: icon, title, a line of text, the content and its buttons. The browser's own modal dialog
// keeps the focus inside, closes on Escape and gives the focus back. On a phone it fills the screen. Its content is
// made new each time it opens.
import { nextTick, ref, useId } from "vue";

import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";

defineProps<{ title: string; text: string; icon: "search" | "edit" | "warning" | "clients" }>();
const emit = defineEmits<{ closed: [] }>();

const COLOURS = {
  search: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  clients: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  edit: "bg-fv-area-teal-bg text-fv-area-teal-ink",
  warning: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
};

const id = useId();
const dialog = ref<HTMLDialogElement | null>(null);
const shown = ref(false);

async function open(): Promise<void> {
  if (shown.value) return;
  dialog.value?.showModal();
  shown.value = true;
  await nextTick();
}

function close(): void {
  dialog.value?.close();
}

function onClose(): void {
  shown.value = false;
  emit("closed");
}

defineExpose({ open, close });
</script>

<template>
  <dialog
    ref="dialog"
    :aria-labelledby="`${id}-title`"
    :aria-describedby="`${id}-text`"
    class="m-auto w-[40rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-border bg-surface p-0 text-left text-text shadow-lg backdrop:bg-fv-scrim max-sm:h-dvh max-sm:max-h-none max-sm:w-screen max-sm:max-w-none max-sm:rounded-none max-sm:border-0"
    @close="onClose"
  >
    <div
      v-if="shown"
      class="flex max-h-[calc(100dvh-4rem)] flex-col max-sm:h-full max-sm:max-h-none"
    >
      <div class="flex items-start gap-3 border-b border-border p-5">
        <span
          aria-hidden="true"
          :class="['grid size-10 shrink-0 place-items-center rounded-lg', COLOURS[icon]]"
        >
          <AppIcon :name="icon" />
        </span>
        <div class="min-w-0 grow">
          <h2
            :id="`${id}-title`"
            class="text-lg font-semibold text-ink-strong"
          >
            {{ title }}
          </h2>
          <p
            :id="`${id}-text`"
            class="text-sm text-ink-muted"
          >
            {{ text }}
          </p>
        </div>
        <button
          type="button"
          class="grid size-8 shrink-0 place-items-center rounded-lg text-ink-muted hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          :aria-label="t('clientSearch.close')"
          @click="close"
        >
          <AppIcon name="close" />
        </button>
      </div>
      <div class="min-h-0 grow overflow-y-auto p-5">
        <slot />
      </div>
      <div class="flex justify-end gap-2 border-t border-border px-5 py-4">
        <slot name="buttons" />
      </div>
    </div>
  </dialog>
</template>
