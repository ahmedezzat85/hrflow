<script setup lang="ts">
// An entry page with no screen yet: only a heading for screen readers and the page title.
import { onMounted } from "vue";

import { t, type TextKey } from "@/i18n";

const props = defineProps<{ titleKey: TextKey }>();

onMounted(() => {
  document.title = t(props.titleKey);
});
</script>

<template>
  <main class="min-h-screen bg-bg text-text">
    <h1 class="sr-only">
      {{ t(props.titleKey) }}
    </h1>
  </main>
</template>
