<script setup lang="ts">
// Test-only: a reply box with buttons like the round 0 ticket screen. "Copy reply" only copies, so it stays on
// while sign-in is unavailable; the others save and use SaveButton.
import { ref } from "vue";

import SaveButton from "@/shared/signin/SaveButton.vue";

const reply = ref("");
const saved = ref<string[]>([]);
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="flex gap-2">
      <SaveButton
        primary
        @click="saved.push('start')"
      >
        Start session
      </SaveButton>
      <SaveButton @click="saved.push('wait')">
        Wait
      </SaveButton>
      <SaveButton @click="saved.push('resolve')">
        Resolve
      </SaveButton>
    </div>
    <label
      for="reply"
      class="font-semibold"
    >Reply to client</label>
    <textarea
      id="reply"
      v-model="reply"
      class="min-h-24 rounded-lg border border-border bg-surface p-2 text-text"
    />
    <div class="flex gap-2">
      <button
        type="button"
        class="rounded-lg border border-border px-4 py-2"
        @click="saved.push('copy')"
      >
        Copy reply
      </button>
      <SaveButton @click="saved.push('sent')">
        Mark as sent
      </SaveButton>
    </div>
    <p data-testid="pressed">
      {{ saved.join(",") }}
    </p>
  </section>
</template>
