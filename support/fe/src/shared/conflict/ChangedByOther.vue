<script setup lang="ts">
// The banner of "someone else changed this" (D-086), for every form whose second save is refused with 409. `saved` is
// that answer. The form marks the changed fields with SavedValue and offers "Discard my changes" and "Save again".
import { computed } from "vue";

import type { components } from "@/api/schema";
import { t } from "@/i18n";

import NotSaved from "./NotSaved.vue";

const props = defineProps<{ saved: components["schemas"]["ChangedByOther"]; marked: boolean }>();

function ago(minutes: number): string {
  const [count, one, many] = minutes < 60
    ? [minutes, "conflict.minute", "conflict.minutes"] as const
    : minutes < 24 * 60
      ? [Math.floor(minutes / 60), "conflict.hour", "conflict.hours"] as const
      : [Math.floor(minutes / (24 * 60)), "conflict.day", "conflict.days"] as const;
  if (count < 1) return t("conflict.justNow");
  return count === 1 ? t(one) : t(many, { count: String(count) });
}

const who = computed(() => {
  const { saved_by: name, minutes_ago: minutes } = props.saved;
  if (typeof minutes !== "number") return t("conflict.savedNoTime");
  return name ? t("conflict.savedBy", { name, when: ago(minutes) }) : t("conflict.savedByUnknown", { when: ago(minutes) });
});
</script>

<template>
  <NotSaved
    :title="t('conflict.title')"
    :text="`${who} ${marked ? t('conflict.check') : t('conflict.nothingMarked')}`"
  />
</template>
