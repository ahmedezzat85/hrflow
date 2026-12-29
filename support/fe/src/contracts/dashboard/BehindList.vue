<script setup lang="ts">
// The contracts behind one number of the start page (CON-8).
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ContractTable from "../ContractTable.vue";
import type { Show } from "./dashboard";

const props = defineProps<{ show: Show }>();

const TITLES: Record<Show, TextKey> = {
  covered: "dashboard.titleCovered", not_covered: "dashboard.titleNotCovered", ending: "dashboard.titleEnding",
};
const found = ref<components["schemas"]["Behind"] | null>(null);
const failed = ref(false);

async function load(): Promise<void> {
  failed.value = false;
  try {
    const { data } = await api.GET("/api/dashboard/contracts", { params: { query: { show: props.show } } });
    if (data) found.value = data;
    else failed.value = true;
  } catch {
    failed.value = true;
  }
}
onMounted(load);

const summary = computed(() => {
  const { total = 0, rows = [] } = found.value ?? {};
  if (total > rows.length) return t("contractList.first", { shown: String(rows.length), count: String(total) });
  return t(total === 1 ? "contractList.one" : "contractList.many", { count: String(total) });
});
</script>

<template>
  <nav
    :aria-label="t('contractPage.trail')"
    class="mb-3 text-sm text-ink-muted"
  >
    <RouterLink
      :to="{ name: 'contracts-home' }"
      class="link"
    >
      {{ t("menu.dashboard") }}
    </RouterLink>
    <span aria-hidden="true"> › </span>{{ t(TITLES[show]) }}
  </nav>
  <ErrorState
    v-if="failed"
    @retry="load"
  />
  <LoadingState v-else-if="!found" />
  <div
    v-else-if="!found.rows.length"
    class="flex flex-col items-center gap-2 py-10 text-center"
  >
    <AppIcon name="check" />
    <p class="font-semibold text-ink-strong">
      {{ t("dashboard.emptyList") }}
    </p>
  </div>
  <template v-else>
    <h2 class="text-lg">
      {{ t(TITLES[show]) }}
    </h2>
    <p class="mb-4 text-sm text-ink-muted">
      {{ summary }}
    </p>
    <ContractTable :rows="found.rows" />
  </template>
</template>
