<script setup lang="ts">
import { t } from "@/i18n";

import EmptyState from "./states/EmptyState.vue";
</script>

<template>
  <EmptyState
    data-page="not-found"
    :title="t('common.notFound')"
    :text="t('common.notFoundText')"
  />
</template>
