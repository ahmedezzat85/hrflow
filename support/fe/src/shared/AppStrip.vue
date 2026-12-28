<script setup lang="ts">
// The strip of apps on the left (round 0): only the apps and HRFlow areas the person may open.
import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";
import AppLogo from "./AppLogo.vue";
import type { AppId, StripEntry } from "./nav";

defineProps<{ entries: StripEntry[]; current: AppId; homeHref: string }>();
</script>

<template>
  <nav
    :aria-label="t('apps.label')"
    class="flex w-17 shrink-0 flex-col items-center gap-1.5 border-r border-rail-border bg-rail-bg py-3.5"
  >
    <a
      :href="homeHref"
      :aria-label="t('apps.home')"
      class="mb-2 grid size-10 place-items-center rounded-tile text-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <AppLogo class="size-6" />
    </a>
    <a
      v-for="entry in entries"
      :key="entry.id"
      :href="entry.href"
      :data-app="entry.id"
      :aria-current="entry.id === current ? 'page' : undefined"
      :title="entry.external ? t('apps.opensHrflow') : undefined"
      :class="[
        'relative flex min-h-13.5 w-14 flex-col items-center justify-center gap-1 rounded-strip px-0.5 py-1.5 text-center text-strip font-semibold focus-visible:outline-2 focus-visible:outline-accent',
        entry.id === current ? 'bg-rail-active-bg text-rail-active-color shadow-strip before:absolute before:inset-y-3 before:left-0 before:w-0.75 before:rounded-full before:bg-brand' : 'text-rail-idle hover:bg-surface',
      ]"
    >
      <AppIcon
        :name="entry.icon"
        class="size-4.5"
      />
      <span>{{ t(entry.labelKey) }}</span>
    </a>
  </nav>
</template>
