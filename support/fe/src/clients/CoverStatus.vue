<script setup lang="ts">
// The cover of one product line today: a mark, a word and why.
import { computed } from "vue";

import AppIcon from "@/shared/AppIcon.vue";

import { shownCover, type LineCover } from "./cover";

const props = defineProps<{ cover: LineCover }>();
const shown = computed(() => shownCover(props.cover));
const TONES = {
  success: { mark: "bg-success-soft text-success", word: "text-success" },
  warning: { mark: "bg-warning-soft text-warning", word: "text-warning" },
  danger: { mark: "bg-danger-soft text-danger", word: "text-danger" },
  info: { mark: "bg-info-soft text-ink-muted", word: "text-ink-label" },
};
</script>

<template>
  <span class="flex items-start gap-2.5">
    <span :class="['mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', TONES[shown.tone].mark]">
      <AppIcon :name="shown.icon" />
    </span>
    <span class="min-w-0 break-words">
      <span :class="['block font-semibold', TONES[shown.tone].word]">{{ shown.label }}</span>
      <span class="block text-sm text-ink-muted">{{ shown.detail }}</span>
    </span>
  </span>
</template>
