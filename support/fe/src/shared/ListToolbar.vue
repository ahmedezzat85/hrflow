<script setup lang="ts" generic="Value extends string">
// The one line above a list, as on HRFlow's Employees page: round pills with their counts on the left, a small search
// box, the list's own filters and then its buttons on the right. Lists share it, so filters look and sit the same.
import { ref } from "vue";

import AppIcon from "./AppIcon.vue";

export interface Pill<V extends string = string> {
  value: V;
  label: string;
  count: number;
  tone?: "warning" | "info" | "danger";
}

defineProps<{ pills: Pill<Value>[]; pillsLabel: string; searchLabel: string }>();
const chosen = defineModel<Value>("chosen", { required: true });
const search = defineModel<string>("search", { required: true });
const box = ref<HTMLInputElement | null>(null);
defineExpose({
  focusSearch(): void {
    box.value?.focus();
    box.value?.select();
  },
});

const TONES = { warning: "bg-warning-soft text-warning", info: "bg-info-soft text-info", danger: "bg-danger-soft text-danger" } as const;
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
    <div
      role="group"
      :aria-label="pillsLabel"
      class="flex flex-wrap gap-2"
    >
      <button
        v-for="pill in pills"
        :key="pill.value"
        type="button"
        :data-pill="pill.value"
        :aria-pressed="chosen === pill.value"
        :class="['inline-flex min-h-7 items-center gap-2 rounded-full px-3 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent max-md:min-h-11',
                 chosen === pill.value ? 'bg-accent text-on-accent'
                 : pill.tone ? TONES[pill.tone] : 'bg-surface text-ink-body']"
        @click="chosen = pill.value"
      >
        <span
          v-if="chosen !== pill.value"
          class="size-1.5 rounded-full bg-current"
          aria-hidden="true"
        />
        {{ pill.label }} <span>{{ pill.count }}</span>
      </button>
    </div>
    <div class="flex flex-wrap items-center gap-2 md:ml-auto max-md:w-full">
      <span class="relative block w-full md:w-58">
        <AppIcon
          name="search"
          class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-muted"
        />
        <input
          ref="box"
          v-model="search"
          type="search"
          class="field pl-9!"
          maxlength="200"
          autocomplete="off"
          data-list-search
          :aria-label="searchLabel"
          :placeholder="searchLabel"
        >
      </span>
      <slot name="filters" />
      <slot name="actions" />
    </div>
  </div>
</template>
