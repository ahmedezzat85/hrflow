<script setup lang="ts">
// A menu page whose screen comes in a later story: the Empty state says so.
import { computed } from "vue";
import { useRoute } from "vue-router";

import { t } from "@/i18n";

import { MENUS } from "./nav";
import EmptyState from "./states/EmptyState.vue";

const route = useRoute();
const item = computed(() => [...MENUS.contracts, ...MENUS.desk].find((i) => i.name === route.name));
</script>

<template>
  <EmptyState
    :data-page="String(route.name)"
    :title="item ? t(item.labelKey) : t('states.emptyTitle')"
    :text="t('states.plannedText')"
  />
</template>
