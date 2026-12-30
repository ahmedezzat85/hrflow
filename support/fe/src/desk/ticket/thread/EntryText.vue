<script setup lang="ts">
// What someone wrote, shown as text (never as HTML), in its own direction, with the "@name"s marked.
import { computed } from "vue";

import { pieces } from "./thread";

const props = withDefaults(defineProps<{ text: string; names?: string[] }>(), { names: () => [] });
const parts = computed(() => pieces(props.text, props.names));
</script>

<template>
  <!-- One line on purpose: white space between the pieces would show. -->
  <!-- eslint-disable vue/multiline-html-element-content-newline, vue/max-attributes-per-line, vue/singleline-html-element-content-newline -->
  <p class="text-base whitespace-pre-wrap text-ink-strong wrap-anywhere" dir="auto" data-testid="entry-text"><template v-for="(part, i) in parts" :key="i"><bdi v-if="part.mention" class="font-semibold text-accent-text" data-testid="mention">{{ part.text }}</bdi><template v-else>{{ part.text }}</template></template></p>
</template>
