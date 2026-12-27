<script setup lang="ts">
// Error: what did not load, what to do, and "Try again".
import { t } from "@/i18n";

import StateCard from "./StateCard.vue";

withDefaults(defineProps<{ title?: string; text?: string }>(), { title: undefined, text: undefined });
defineEmits<{ retry: [] }>();
</script>

<template>
  <StateCard
    icon="warning"
    tone="danger"
    role="alert"
    data-state="error"
    :title="title ?? t('states.errorTitle')"
    :text="text ?? t('states.errorText')"
  >
    <button
      type="button"
      class="rounded-lg bg-accent px-4 py-2 font-semibold text-on-accent hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      @click="$emit('retry')"
    >
      {{ t("states.retry") }}
    </button>
  </StateCard>
</template>
