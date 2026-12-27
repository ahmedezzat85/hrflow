<script setup lang="ts">
// Empty: nothing to show yet. Lists pass their own title, text and main action.
import StateCard from "./StateCard.vue";

defineProps<{ title: string; text: string }>();
</script>

<template>
  <StateCard
    icon="inbox"
    data-state="empty"
    :title="title"
    :text="text"
  >
    <slot />
  </StateCard>
</template>
