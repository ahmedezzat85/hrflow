<script setup lang="ts">
// The coloured square with a client's initials. Decorative: the name is next to it.
import { computed } from "vue";

import { clientInitials } from "./client";

const props = defineProps<{ id: string; name: string }>();

const COLOURS = [
  "bg-fv-area-blue-bg text-fv-area-blue-ink",
  "bg-fv-area-teal-bg text-fv-area-teal-ink",
  "bg-fv-area-violet-bg text-fv-area-violet-ink",
  "bg-fv-area-pink-bg text-fv-area-pink-ink",
  "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
];
// From the id, so a client keeps its colour everywhere and after a new name.
const colour = computed(() => COLOURS[[...props.id].reduce((sum, c) => sum + c.charCodeAt(0), 0) % COLOURS.length]);
</script>

<template>
  <span
    aria-hidden="true"
    :class="['grid size-9 shrink-0 place-items-center rounded-lg text-xs font-bold', colour]"
  >{{ clientInitials(name) }}</span>
</template>
