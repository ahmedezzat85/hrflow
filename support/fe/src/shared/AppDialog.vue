<script setup lang="ts">
// A window over the page: icon, title, a line of text, the content and its buttons. The browser's own modal dialog
// keeps the focus inside, closes on Escape and gives the focus back. On a phone it fills the screen. Its content is
// made new each time it opens.
import { nextTick, ref, useId } from "vue";

import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";

// `locked`: something is being saved. The person cannot close the window until the answer is shown in it.
const props = defineProps<{ title: string; text: string; locked?: boolean; wide?: boolean;
  icon: "search" | "edit" | "warning" | "clients" | "box" | "distributors" | "move" | "lock" | "attach" }>();
const emit = defineEmits<{ closed: [] }>();

const COLOURS = {
  search: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  clients: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  edit: "bg-fv-area-teal-bg text-fv-area-teal-ink",
  warning: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  box: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  distributors: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  move: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  lock: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  attach: "bg-fv-area-blue-bg text-fv-area-blue-ink",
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
  if (props.locked) {
    dialog.value?.showModal(); // the browser can close over a refused Escape (a second press, a phone's back)
    return;
  }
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
    :class="wide ? 'w-[54rem]' : 'w-[40rem]'"
    class="dialog max-sm:h-dvh max-sm:max-h-none max-sm:w-screen max-sm:max-w-none max-sm:rounded-none max-sm:border-0"
    @close="onClose"
    @cancel="props.locked && $event.preventDefault()"
    @keydown.esc="props.locked && $event.preventDefault()"
  >
    <div
      v-if="shown"
      class="flex max-h-[calc(100dvh-4rem)] flex-col max-sm:h-full max-sm:max-h-none"
    >
      <div class="dialog-head">
        <span
          aria-hidden="true"
          :class="['tile tile-large', COLOURS[icon]]"
        >
          <AppIcon :name="icon" />
        </span>
        <div class="min-w-0 grow">
          <h2
            :id="`${id}-title`"
            class="dialog-title wrap-anywhere"
          >
            {{ title }}
          </h2>
          <p
            :id="`${id}-text`"
            class="text-sm text-ink-muted wrap-anywhere"
          >
            {{ text }}
          </p>
        </div>
        <button
          type="button"
          class="btn-icon"
          :aria-label="t('clientSearch.close')"
          :disabled="locked"
          @click="close"
        >
          <AppIcon name="close" />
        </button>
      </div>
      <div class="dialog-body min-h-0 grow overflow-y-auto">
        <slot />
      </div>
      <div class="dialog-foot">
        <slot name="buttons" />
      </div>
    </div>
  </dialog>
</template>
