<script setup lang="ts">
// "Shared faults" (OPS-3): one fault that hits several clients, those still open first. A fault is started from a
// ticket.
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { moment } from "../deadline";
import { TONES } from "../ticket/ticket";
import type { FaultRow } from "./faults";

const rows = ref<FaultRow[] | null>(null);
const failed = ref(false);

async function load(): Promise<void> {
  failed.value = false;
  const answer = await api.GET("/api/desk/faults").catch(() => null);
  if (answer?.data) rows.value = answer.data;
  else failed.value = true;
}
onMounted(load);

function state(row: FaultRow): string {
  if (row.open) return t("faults.openSince", { at: row.since ? moment(row.since) : "" });
  return row.ended ? t("faults.closedOn", { at: moment(row.ended) }) : t("faults.closed");
}

const COLUMNS = ["number", "fault", "state", "tickets", "lead"] as const;
</script>

<template>
  <div
    class="flex flex-col gap-3"
    data-testid="faults"
  >
    <p class="text-md text-ink-muted">
      {{ t("faults.about") }}
    </p>
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <LoadingState v-else-if="!rows" />
    <EmptyState
      v-else-if="!rows.length"
      :title="t('faults.emptyTitle')"
      :text="t('faults.emptyText')"
    />
    <section
      v-else
      class="card overflow-x-auto"
    >
      <table class="w-full min-w-[36rem] text-left text-text">
        <thead>
          <tr class="border-b border-fv-line text-sm text-ink-muted">
            <th
              v-for="column in COLUMNS"
              :key="column"
              scope="col"
              class="px-4 py-2 font-semibold"
            >
              {{ t(`faults.columns.${column}`) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.id"
            class="border-b border-fv-line last:border-0"
          >
            <td class="px-4 py-3 whitespace-nowrap">
              <RouterLink
                class="link font-semibold"
                :to="{ name: 'desk-fault', params: { id: row.id } }"
              >
                {{ row.number }}
              </RouterLink>
            </td>
            <td class="px-4 py-3">
              <bdi class="block font-semibold text-ink-strong wrap-anywhere">{{ row.title }}</bdi>
              <span class="text-sm text-ink-muted">{{ row.product_name }}</span>
            </td>
            <td class="px-4 py-3">
              <span :class="['pill', row.open ? TONES.danger : TONES.success]">{{ state(row) }}</span>
            </td>
            <td class="px-4 py-3">
              {{ row.tickets }}
            </td>
            <td class="px-4 py-3">
              <bdi>{{ row.lead }}</bdi>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
