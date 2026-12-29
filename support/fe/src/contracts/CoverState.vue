<script setup lang="ts">
// The cover column: an icon, "Covered" or not, and why. The server decides; this only writes it.
import { computed } from "vue";

import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { dateText } from "./contract";

// `banner`: the large form at the head of a contract's page.
const props = defineProps<{ cover: components["schemas"]["Standing"]; banner?: boolean }>();

const LOOKS = {
  covered: { icon: "check", colour: "text-fv-area-green-ink", title: "contractList.covered" },
  ending: { icon: "warning", colour: "text-fv-area-ochre-ink", title: "contractList.covered" },
  waiting: { icon: "warning", colour: "text-fv-area-ochre-ink", title: "contractList.notYet" },
  none: { icon: "close", colour: "text-fv-area-danger-ink", title: "contractList.notCovered" },
  open: { icon: "info", colour: "text-fv-area-blue-ink", title: "contractList.notCovered" }, // a deal not agreed
} as const;
const BOXES = {
  covered: "bg-fv-area-green-bg",
  ending: "bg-fv-area-ochre-bg",
  waiting: "bg-fv-area-ochre-bg",
  none: "bg-fv-area-danger-bg",
  open: "border border-fv-line",
} as const;
const kind = computed(() => (["not_agreed", "no_products"].includes(props.cover.note) ? "open" : props.cover.state));
const look = computed(() => LOOKS[kind.value]);
// "in 1 days" is not English: the last two days have their own words.
const NEAR: Record<number, string> = { 0: "ends_today", 1: "ends_tomorrow" };
const note = computed(() =>
  t(`contractList.note.${(props.cover.note === "ends_in" && NEAR[props.cover.days ?? -1]) || props.cover.note}` as TextKey, {
    days: String(props.cover.days ?? ""),
    date: props.cover.on ? dateText(props.cover.on, "long") : "",
  }),
);
</script>

<template>
  <span :class="['flex items-start', banner ? ['gap-3 rounded-xl p-4', BOXES[kind]] : 'gap-2']">
    <AppIcon
      :name="look.icon"
      :class="['shrink-0', banner ? 'mt-1' : 'mt-0.5 size-3.5!', look.colour]"
    />
    <span>
      <span :class="['block font-semibold', look.colour, banner && 'text-lg']">{{ t(look.title) }}</span>
      <span
        v-if="banner"
        class="block"
      >{{ note.charAt(0).toUpperCase() + note.slice(1) }}.</span>
      <span
        v-else
        class="block text-sm text-ink-muted"
      >{{ note }}</span>
    </span>
  </span>
</template>
