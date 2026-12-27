<script setup lang="ts">
// "Sign out everywhere?" (round 0, SignOutAll): a modal dialog with Cancel and the action. The browser's own
// modal dialog keeps focus inside, closes on Escape and gives focus back to what opened it.
import { ref } from "vue";

import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";

defineProps<{ busy: boolean; failed: boolean }>();
const emit = defineEmits<{ confirm: []; closed: [] }>();

const dialog = ref<HTMLDialogElement | null>(null);

function open(): void {
  dialog.value?.showModal();
}

function close(): void {
  dialog.value?.close();
}

defineExpose({ open, close });
</script>

<template>
  <dialog
    ref="dialog"
    aria-labelledby="sign-out-all-title"
    aria-describedby="sign-out-all-text"
    data-testid="sign-out-all-dialog"
    class="m-auto w-[28rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-border bg-surface p-0 text-text shadow-lg backdrop:bg-fv-scrim"
    @close="emit('closed')"
  >
    <div class="flex items-start gap-3 border-b border-border p-5">
      <span
        aria-hidden="true"
        class="grid size-10 shrink-0 place-items-center rounded-lg bg-fv-area-orange-bg text-fv-area-orange-ink"
      >
        <AppIcon name="devices" />
      </span>
      <div class="min-w-0 grow">
        <h2
          id="sign-out-all-title"
          class="text-lg font-semibold text-ink-strong"
        >
          {{ t("signOut.allTitle") }}
        </h2>
        <p
          id="sign-out-all-text"
          class="text-sm text-text-muted"
        >
          {{ t("signOut.allText") }}
        </p>
      </div>
      <button
        type="button"
        class="grid size-8 shrink-0 place-items-center rounded-lg text-text-muted hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        :aria-label="t('signOut.close')"
        @click="close"
      >
        <AppIcon name="close" />
      </button>
    </div>
    <div class="p-5">
      <p class="rounded-lg bg-fv-area-blue-bg px-3 py-2 text-sm text-fv-area-blue-ink">
        {{ t("signOut.allNote") }}
      </p>
      <p
        v-if="failed"
        role="alert"
        class="mt-3 text-sm text-danger"
      >
        {{ t("signOut.failed") }}
      </p>
    </div>
    <div class="flex justify-end gap-2 border-t border-border px-5 py-4">
      <button
        type="button"
        class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="close"
      >
        {{ t("signOut.cancel") }}
      </button>
      <button
        type="button"
        class="rounded-lg bg-accent px-4 py-2 font-semibold text-on-accent hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
        :disabled="busy"
        data-testid="sign-out-all-confirm"
        @click="emit('confirm')"
      >
        {{ t("signOut.allAction") }}
      </button>
    </div>
  </dialog>
</template>
