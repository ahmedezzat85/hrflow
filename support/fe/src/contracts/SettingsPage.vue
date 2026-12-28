<script setup lang="ts">
// Settings of Contracts: each person sees only the parts they may use. Today that is "Supported products"
// (CLI-4); the parts for the other settings permissions come in later stories.
import { computed } from "vue";

import PlannedPage from "@/shared/PlannedPage.vue";
import { useSession } from "@/shared/session";

import ProductsPage from "./products/ProductsPage.vue";

const session = useSession();
const seesProducts = computed(() =>
  ["contracts.client.read", "contracts.client.write"].some((p) => session.person?.permissions.has(p)));
</script>

<template>
  <ProductsPage v-if="seesProducts" />
  <PlannedPage v-else />
</template>
