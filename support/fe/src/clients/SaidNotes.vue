<script setup lang="ts">
// Over a client's parts: what was just changed, with Undo where there is one, and a page that could not be read again.
import { t } from "@/i18n";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { Said } from "./form";

defineProps<{ said: Said | null; mayUndo: boolean; outdated: boolean }>();
defineEmits<{ undo: [id: string]; retry: [] }>();
</script>

<template>
  <div
    role="status"
    data-testid="client-said"
  >
    <div
      v-if="said"
      class="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-fv-area-teal-bg p-4"
    >
      <div class="min-w-0 break-words">
        <p class="font-semibold text-fv-area-teal-ink">
          {{ said.title }}
        </p>
        <p
          v-if="said.text"
          class="text-sm text-text"
        >
          {{ said.text }}
        </p>
      </div>
      <SaveButton
        v-if="said.undo && mayUndo"
        @click="$emit('undo', said.undo)"
      >
        {{ t("client.undo") }}
      </SaveButton>
    </div>
  </div>

  <div
    v-if="outdated"
    role="alert"
    class="mt-4 flex flex-wrap items-center gap-3 card p-4"
  >
    {{ t("client.outdated") }}
    <button
      type="button"
      class="link"
      @click="$emit('retry')"
    >
      {{ t("states.retry") }}
    </button>
  </div>
</template>
