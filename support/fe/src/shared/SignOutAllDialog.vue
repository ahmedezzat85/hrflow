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
    class="dialog w-[28rem]"
    @close="emit('closed')"
  >
    <div class="dialog-head">
      <span
        aria-hidden="true"
        class="tile tile-large bg-fv-area-orange-bg text-fv-area-orange-ink"
      >
        <AppIcon name="devices" />
      </span>
      <div class="min-w-0 grow">
        <h2
          id="sign-out-all-title"
          class="dialog-title"
        >
          {{ t("signOut.allTitle") }}
        </h2>
        <p
          id="sign-out-all-text"
          class="text-sm text-ink-muted"
        >
          {{ t("signOut.allText") }}
        </p>
      </div>
      <button
        type="button"
        class="btn-icon"
        :aria-label="t('signOut.close')"
        @click="close"
      >
        <AppIcon name="close" />
      </button>
    </div>
    <div class="dialog-body">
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
    <div class="dialog-foot">
      <button
        type="button"
        class="btn btn-quiet"
        @click="close"
      >
        {{ t("signOut.cancel") }}
      </button>
      <button
        type="button"
        class="btn btn-fill"
        :disabled="busy"
        data-testid="sign-out-all-confirm"
        @click="emit('confirm')"
      >
        {{ t("signOut.allAction") }}
      </button>
    </div>
  </dialog>
</template>
