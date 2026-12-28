<script setup lang="ts">
// The red "Not saved" banner of a form. It takes the focus: the button that was pressed is off while saving, and the
// banner may be above what is in view. With `stay` the focus stays: for what is saved by itself while the person
// types elsewhere.
import { onMounted, ref } from "vue";

import AppIcon from "../AppIcon.vue";

const props = defineProps<{ title: string; text: string; stay?: boolean }>();

const banner = ref<HTMLElement | null>(null);
onMounted(() => props.stay || banner.value?.focus());
</script>

<template>
  <div
    ref="banner"
    role="alert"
    tabindex="-1"
    data-testid="not-saved"
    class="flex items-start gap-3 rounded-lg bg-fv-area-danger-bg p-4 text-fv-area-danger-ink outline-none"
  >
    <AppIcon
      name="warning"
      class="mt-1"
    />
    <div class="min-w-0 wrap-anywhere">
      <p class="font-semibold">
        {{ title }}
      </p>
      <p class="text-sm">
        {{ text }}
      </p>
    </div>
  </div>
</template>
