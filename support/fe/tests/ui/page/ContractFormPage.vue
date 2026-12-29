<script setup lang="ts">
// Test-only: the new contract window, and what it hands on. Nothing in the app opens it before it can save.
import { ref } from "vue";

import NewContract from "@/contracts/NewContract.vue";

const form = ref<InstanceType<typeof NewContract> | null>(null);
const chosen = ref("");
</script>

<template>
  <section class="text-text">
    <button
      type="button"
      class="btn"
      @click="form?.open()"
    >
      New contract
    </button>
    <button
      type="button"
      data-testid="forget"
      @click="chosen = ''"
    >
      Forget
    </button>
    <output data-testid="chosen">{{ chosen }}</output>
    <NewContract
      ref="form"
      @next="chosen = JSON.stringify($event)"
    />
  </section>
</template>
