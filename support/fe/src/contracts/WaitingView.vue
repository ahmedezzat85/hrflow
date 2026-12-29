<script setup lang="ts">
// Waiting for confirmation (CON-13): new cloud subscriptions no manager has answered, oldest first. Work can start
// meanwhile; past the next working day a row stands out.
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import DirectCoverDialog from "@/clients/DirectCoverDialog.vue";
import type { Said } from "@/clients/form";
import { dateText } from "@/clients/products";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ImportedRequests from "./ImportedRequests.vue";

type Row = components["schemas"]["DirectWaiting"];

const rows = ref<Row[] | null>(null);
const failed = ref(false);
const imported = ref(0); // requests an import left waiting, shown above
const said = ref<Said | null>(null);
const dialog = ref<InstanceType<typeof DirectCoverDialog> | null>(null);
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  let found: Row[] | undefined;
  try {
    found = (await api.GET("/api/contracts/waiting")).data?.rows;
  } catch {
    found = undefined;
  }
  if (mine !== asked) return;
  if (found) rows.value = found;
  else failed.value = true;
}
onMounted(read);

const CELL = "block min-w-0 break-words py-1 md:table-cell md:px-3 md:py-3 md:align-top md:first:pl-4 md:last:pr-4";

/** With the site on a phone, under the product on a wide screen (WaitList, PhoneWait). */
function boughtText(row: Row, wide: boolean): string {
  if (row.distributor_name) return t(wide ? "client.boughtThroughName" : "waiting.bought", { name: row.distributor_name });
  if (row.bought === "direct") return t(wide ? "client.direct" : "waiting.direct");
  return t(wide ? "client.boughtNotSet" : "waiting.boughtNotSet");
}

function ask(row: Row, mode: "confirm" | "refuse"): void {
  dialog.value?.open({ mode, kind: "cloud", clientName: row.client_name, siteName: row.site_name,
    productName: row.product_name, cover: { id: row.id, version: row.version, start_date: row.start_date, end_date: null } });
}

function saved(now: Said): void {
  said.value = now;
  void read();
}
</script>

<template>
  <ImportedRequests @count="imported = $event" />
  <p
    v-if="!imported || rows?.length"
    class="mb-4 text-ink-muted"
  >
    {{ t("waiting.text") }}
  </p>
  <div role="status">
    <div
      v-if="said"
      class="mb-4 rounded-xl bg-fv-area-teal-bg p-4"
    >
      <p class="font-semibold text-fv-area-teal-ink">
        {{ said.title }}
      </p>
      <p class="text-sm text-text">
        {{ said.text }}
      </p>
    </div>
  </div>
  <ErrorState
    v-if="failed"
    @retry="read()"
  />
  <LoadingState v-else-if="!rows" />
  <EmptyState
    v-else-if="rows.length === 0 && !imported"
    :title="t('waiting.empty')"
    :text="t('waiting.emptyText')"
  />
  <div
    v-else-if="rows.length"
    class="card overflow-hidden"
  >
    <table
      role="table"
      :aria-label="t('menu.toConfirm')"
      class="block w-full border-collapse text-left text-text md:table md:table-fixed"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="head in (['client', 'product', 'added', 'waiting'] as const)"
            :key="head"
            role="columnheader"
            scope="col"
            class="table-head first:pl-4"
          >
            {{ t(`waiting.${head}`) }}
          </th>
          <th
            role="columnheader"
            scope="col"
            class="table-head md:w-56"
          >
            <span class="sr-only">{{ t("waiting.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="row in rows"
          :key="row.id"
          role="row"
          class="flex flex-col border-b border-fv-line px-4 py-3 last:border-b-0 md:table-row md:p-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold']"
          >
            <RouterLink
              :to="{ name: 'contracts-client', params: { id: row.client_id } }"
              class="link"
            >
              <bdi>{{ row.client_name }}</bdi>
            </RouterLink>
            <span class="block text-sm font-normal text-ink-muted">
              <bdi>{{ row.site_name }}</bdi><template v-if="row.joined_from_site_name"> ({{ t("waiting.joined", { site: row.joined_from_site_name }) }})</template>
              <span class="md:hidden">{{ " · " }}<bdi>{{ boughtText(row, false) }}</bdi></span>
            </span>
          </th>
          <td
            role="cell"
            :class="CELL"
          >
            <bdi>{{ row.product_name }}</bdi>
            <span class="text-sm text-ink-muted max-md:hidden md:block"><bdi>{{ boughtText(row, true) }}</bdi></span>
          </td>
          <td
            role="cell"
            :class="[CELL, 'max-md:order-1']"
          >
            <span class="md:hidden">{{ `${t("waiting.added")} ` }}</span>{{ dateText(row.added_on) }}
            <span
              v-if="row.added_by"
              class="text-ink-muted md:block md:text-sm"
            >{{ t("waiting.addedBy", { name: row.added_by }) }}</span>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span class="flex items-start gap-2">
              <span :class="['mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', row.late_working_days ? 'bg-danger-soft text-danger' : 'bg-info-soft text-ink-muted']">
                <AppIcon :name="row.late_working_days ? 'close' : 'info'" />
              </span>
              <span>
                <span :class="['block font-semibold', row.late_working_days ? 'text-danger' : 'text-ink-label']">{{ t(row.late_working_days ? "waiting.late" : "waiting.new") }}</span>
                <span class="block text-sm text-ink-muted">{{ row.late_working_days === 1 ? t("waiting.lateDay")
                  : row.late_working_days ? t("waiting.lateDays", { n: String(row.late_working_days) })
                    : t("waiting.answerBy", { date: dateText(row.answer_by) }) }}</span>
              </span>
            </span>
          </td>
          <td
            role="cell"
            :class="[CELL, 'max-md:order-2 max-md:pt-2 md:text-right']"
          >
            <span class="inline-flex flex-wrap gap-2">
              <button
                type="button"
                class="btn btn-fill btn-row md:order-2"
                :aria-label="t('direct.for', { action: t('direct.confirm'), product: `${row.client_name}, ${row.product_name}` })"
                @click="ask(row, 'confirm')"
              >
                {{ t("direct.confirm") }}
              </button>
              <button
                type="button"
                class="btn btn-outline btn-row md:order-1"
                :aria-label="t('direct.for', { action: t('direct.refuse'), product: `${row.client_name}, ${row.product_name}` })"
                @click="ask(row, 'refuse')"
              >
                {{ t("direct.refuse") }}
              </button>
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <DirectCoverDialog
    ref="dialog"
    @saved="saved"
    @stale="read()"
  />
</template>
