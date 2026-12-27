<script setup lang="ts">
// Loading: skeleton rows in the card, announced once to screen readers.
import { t } from "@/i18n";

withDefaults(defineProps<{ rows?: number }>(), { rows: 6 });
</script>

<template>
  <section
    class="mx-auto max-w-5xl overflow-hidden rounded-xl border border-border bg-surface"
    aria-busy="true"
    data-state="loading"
  >
    <p
      role="status"
      class="sr-only"
    >
      {{ t("states.loading") }}
    </p>
    <div
      v-for="row in rows"
      :key="row"
      aria-hidden="true"
      class="flex items-center gap-5 border-b border-border px-4 py-4 last:border-b-0"
    >
      <span class="size-8 shrink-0 animate-pulse rounded-lg bg-bg-subtle" />
      <span class="h-2.5 w-1/5 animate-pulse rounded-full bg-bg-subtle" />
      <span class="ml-auto h-2.5 w-1/5 animate-pulse rounded-full bg-bg-subtle" />
      <span class="h-2.5 w-1/4 animate-pulse rounded-full bg-bg-subtle max-sm:hidden" />
    </div>
  </section>
</template>
