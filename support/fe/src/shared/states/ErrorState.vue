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
      class="btn btn-fill"
      @click="$emit('retry')"
    >
      {{ t("states.retry") }}
    </button>
  </StateCard>
</template>
