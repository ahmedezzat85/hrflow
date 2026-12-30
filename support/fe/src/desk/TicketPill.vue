<script setup lang="ts">
// A ticket's status as a pill. With `priority`, an unfinished high or critical ticket says so too.
import { computed } from "vue";

import { t, type TextKey } from "@/i18n";

import { isDone, statusText, type PlaceTicket } from "./placeTickets";
import { TONES } from "./ticket/ticket";

const props = defineProps<{ ticket: PlaceTicket; priority?: boolean }>();
const urgent = computed(() => !!props.priority && !isDone(props.ticket) && props.ticket.priority !== "normal");
const text = computed(() => [statusText(props.ticket),
  urgent.value ? t(`ticket.priorities.${props.ticket.priority}` as TextKey) : ""].filter(Boolean).join(" · "));
const tone = computed(() => {
  if (isDone(props.ticket)) return TONES.success;
  if (urgent.value) return TONES.danger;
  return props.ticket.status === "waiting" ? TONES.warning : TONES.info;
});
</script>

<template>
  <span :class="['pill inline-flex shrink-0 items-center gap-1.5', tone]">
    <span
      aria-hidden="true"
      class="size-1.5 rounded-full bg-current"
    />{{ text }}
  </span>
</template>
