<script setup lang="ts">
// The strip of apps on the left (round 0): only the apps and HRFlow areas the person may open.
import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";
import type { AppId, StripEntry } from "./nav";

defineProps<{ entries: StripEntry[]; current: AppId; homeHref: string }>();
</script>

<template>
  <nav
    :aria-label="t('apps.label')"
    class="flex w-20 shrink-0 flex-col items-center gap-1 border-r border-rail-border bg-rail-bg py-3"
  >
    <a
      :href="homeHref"
      :aria-label="t('apps.home')"
      class="mb-2 grid size-11 place-items-center rounded-full bg-accent font-bold text-on-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >HF</a>
    <a
      v-for="entry in entries"
      :key="entry.id"
      :href="entry.href"
      :data-app="entry.id"
      :aria-current="entry.id === current ? 'page' : undefined"
      :title="entry.external ? t('apps.opensHrflow') : undefined"
      :class="[
        'flex w-[4.25rem] flex-col items-center gap-1 rounded-xl px-1 py-2 text-center text-xs font-semibold focus-visible:outline-2 focus-visible:outline-accent',
        entry.id === current ? 'bg-rail-active-bg text-rail-active-color shadow-sm' : 'text-rail-idle hover:bg-surface',
      ]"
    >
      <AppIcon
        :name="entry.icon"
        class="text-xl"
      />
      <span>{{ t(entry.labelKey) }}</span>
    </a>
  </nav>
</template>
