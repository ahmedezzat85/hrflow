<script setup lang="ts">
// Test-only: choosing or adding a client and its site in a form. "Next" does what a form does before it goes on.
import { ref } from "vue";

import type { Chosen } from "@/clients/client";
import ClientPicker from "@/clients/ClientPicker.vue";

const client = ref<Chosen | null>(null);
const site = ref<string | null>(null);
const picker = ref<InstanceType<typeof ClientPicker> | null>(null);
const next = ref("");

async function goOn(): Promise<void> {
  next.value = (await picker.value?.finish()) ? "goes on" : "waits";
}
</script>

<template>
  <section class="max-w-2xl text-text">
    <ClientPicker
      ref="picker"
      v-model:client="client"
      v-model:site="site"
      can-add
    />
    <label class="mt-4 block">What is wrong?
      <input class="border border-field-outline bg-surface"></label>
    <button
      type="button"
      @click="goOn"
    >
      Next
    </button>
    <output data-testid="picked">{{ JSON.stringify({ client: client?.id ?? null, site }) }}</output>
    <output data-testid="next">{{ next }}</output>
  </section>
</template>
