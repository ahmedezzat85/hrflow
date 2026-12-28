<script setup lang="ts">
// No access: the page exists, but not for this person. "Go home" opens the app's first page they may see.
import { t } from "@/i18n";

import StateCard from "./StateCard.vue";

withDefaults(defineProps<{ title?: string; text?: string; homeHref?: string | null }>(), {
  title: undefined,
  text: undefined,
  homeHref: null,
});
</script>

<template>
  <StateCard
    icon="lock"
    data-state="no-access"
    :title="title ?? t('states.noAccessTitle')"
    :text="text ?? t('states.noAccessText')"
  >
    <a
      v-if="homeHref"
      :href="homeHref"
      class="btn btn-fill"
    >
      {{ t("states.goHome") }}
    </a>
  </StateCard>
</template>
