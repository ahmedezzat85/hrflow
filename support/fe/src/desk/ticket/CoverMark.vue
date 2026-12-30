<script setup lang="ts">
// The cover answer in short: icon and words, never colour alone.
import type { Shown } from "@/clients/cover";
import AppIcon from "@/shared/AppIcon.vue";

import { TONES } from "./ticket";

defineProps<{ cover: Shown; detail?: boolean }>();
</script>

<template>
  <span class="flex min-w-0 items-start gap-2">
    <span
      aria-hidden="true"
      :class="['grid size-6 shrink-0 place-items-center rounded-full', TONES[cover.tone]]"
    ><AppIcon :name="cover.icon" /></span>
    <span class="min-w-0">
      <span class="block text-md font-semibold text-ink-strong">{{ cover.label }}</span>
      <span
        v-if="detail"
        class="block text-xs text-text wrap-anywhere"
      >{{ cover.detail }}</span>
    </span>
  </span>
</template>
