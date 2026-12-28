<script setup lang="ts">
// The card the common states share: an icon tile, a title, a line of text and an action (round 0 design).
import AppIcon from "../AppIcon.vue";

defineProps<{
  icon: "inbox" | "warning" | "lock";
  title: string;
  text: string;
  tone?: "plain" | "danger";
  role?: "alert" | "status";
}>();
</script>

<template>
  <section
    :role="role"
    :class="[
      'mx-auto flex max-w-3xl flex-col items-center gap-3 card px-6 py-12 text-center',
      tone === 'danger' ? 'border-danger' : '',
    ]"
  >
    <span
      :class="[
        'tile size-12',
        tone === 'danger' ? 'bg-fv-area-orange-bg text-fv-area-orange-ink' : 'bg-fv-area-blue-bg text-fv-area-blue-ink',
      ]"
    >
      <AppIcon
        :name="icon"
        class="size-6"
      />
    </span>
    <h2 class="text-lg">
      {{ title }}
    </h2>
    <p class="max-w-md text-ink-muted">
      {{ text }}
    </p>
    <div class="mt-1 flex gap-2">
      <slot />
    </div>
  </section>
</template>
