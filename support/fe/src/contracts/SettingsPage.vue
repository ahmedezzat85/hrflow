<script setup lang="ts">
// Settings of Contracts: each person sees only the parts they may use: "Supported products" (CLI-4, with the versions
// of SYS-1) and "SLA and support hours" (CON-7). The parts for the other settings permissions come in later stories.
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { t } from "@/i18n";
import VersionProducts from "@/releases/VersionProducts.vue";
import PlannedPage from "@/shared/PlannedPage.vue";
import { useSession } from "@/shared/session";

import ProductsPage from "./products/ProductsPage.vue";
import SlaPage from "./sla/SlaPage.vue";

const session = useSession();
const route = useRoute();
const has = (p: string) => session.person?.permissions.has(p) ?? false;

const parts = computed(() => [
  ...(has("contracts.client.read") || has("contracts.client.write") || has("desk.release.manage")
    ? [{ id: "products" as const, label: t("products.heading") }] : []),
  ...(has("contracts.agreement.read") ? [{ id: "sla" as const, label: t("sla.part") }] : []),
]);
const shown = computed(() => (parts.value.find((one) => one.id === route.query.part) ?? parts.value[0])?.id);
</script>

<template>
  <nav
    v-if="parts.length > 1"
    class="card mb-4 flex w-fit max-w-full flex-wrap gap-1 p-1"
    :aria-label="t('menu.settings')"
  >
    <RouterLink
      v-for="one in parts"
      :key="one.id"
      :to="{ query: { part: one.id } }"
      :aria-current="shown === one.id ? 'page' : undefined"
      :class="['btn btn-quiet btn-row', shown === one.id && 'bg-brand-wash text-brand-ink']"
    >
      {{ one.label }}
    </RouterLink>
  </nav>
  <VersionProducts
    v-if="shown === 'products' && !has('contracts.client.read') && has('desk.release.manage')"
    home="/contracts/"
  />
  <ProductsPage v-else-if="shown === 'products'" />
  <SlaPage v-else-if="shown === 'sla'" />
  <PlannedPage v-else />
</template>
