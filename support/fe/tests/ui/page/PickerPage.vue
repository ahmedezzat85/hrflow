<script setup lang="ts">
// Test-only: choosing a client and its site in a form, with adding allowed (as CLI-3c will use it).
import { ref } from "vue";

import type { ClientRow, NewClient } from "@/clients/client";
import ClientPicker from "@/clients/ClientPicker.vue";

const client = ref<ClientRow | null>(null);
const site = ref<string | null>(null);
const added = ref<NewClient | null>(null);
</script>

<template>
  <section class="max-w-2xl text-text">
    <ClientPicker
      v-model:client="client"
      v-model:site="site"
      can-add
      @add="added = $event"
    />
    <output data-testid="picked">{{ JSON.stringify({ client: client?.id ?? null, site, added }) }}</output>
  </section>
</template>
