<script setup lang="ts">
// The client's contracts, running and past. The server names them only to who may read contracts. Both apps show this
// list; the contract page is in Contracts, so only there a number opens it.
import { RouterLink } from "vue-router";

import { t } from "@/i18n";

import type { ClientCover } from "./cover";
import { dateText, shortDay } from "./products";

defineProps<{ contracts: ClientCover["contracts"]; linked: boolean }>();

const CELL = "block min-w-0 py-1 break-words md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const HEAD = "table-head first:pl-4 last:pr-4";
const LABEL = "block text-xs font-semibold text-ink-muted md:hidden";
const STATUS = {
  active: { text: "cover.active", pill: "bg-success-soft text-success" },
  agreed: { text: "cover.agreed", pill: "bg-warning-soft text-warning" },
  ended: { text: "cover.endedStatus", pill: "border border-fv-line text-ink-muted" },
  cancelled: { text: "cover.cancelled", pill: "border border-fv-line text-ink-muted" },
} as const;
const status = (name: string) => STATUS[name as keyof typeof STATUS];
const period = (from: string | null, to: string | null) =>
  from && to ? t("cover.range", { from: shortDay(from), to: shortDay(to) }) : t("client.notSet");
</script>

<template>
  <section
    v-if="contracts.length > 0"
    class="mt-5 card p-4"
    aria-labelledby="client-contracts"
    data-testid="client-contracts"
  >
    <h3
      id="client-contracts"
      class="card-title mb-2"
    >
      {{ t("cover.history") }}
    </h3>
    <table
      role="table"
      aria-labelledby="client-contracts"
      class="block w-full border-collapse md:table md:table-fixed"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="head in [t('cover.contractHead'), t('cover.period'), t('cover.sites'), t('cover.status')]"
            :key="head"
            role="columnheader"
            scope="col"
            :class="HEAD"
          >
            {{ head }}
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="contract in contracts"
          :key="contract.id"
          role="row"
          class="block border-t border-fv-line py-3 md:table-row md:border-t-0 md:py-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold text-ink-strong']"
          >
            <RouterLink
              v-if="linked"
              :to="{ name: 'contracts-contract', params: { id: contract.id } }"
              class="link"
            >
              <bdi>{{ contract.number }}</bdi>
            </RouterLink>
            <bdi v-else>{{ contract.number }}</bdi>
            <span
              v-if="contract.paid_job"
              class="block text-xs font-normal text-ink-muted"
            >{{ t("cover.paidJob") }}</span>
          </th>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="LABEL"
            >{{ t("cover.period") }}</span>
            {{ period(contract.start_date, contract.end_date) }}
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="LABEL"
            >{{ t("cover.sites") }}</span>
            <bdi>{{ contract.sites.join(", ") }}</bdi>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span :class="['pill inline-flex items-center gap-1.5', status(contract.status).pill]">
              <span
                aria-hidden="true"
                class="size-1.5 rounded-full bg-current"
              />{{ t(status(contract.status).text) }}
            </span>
            <span
              v-if="contract.never_released_on"
              class="block text-xs text-ink-muted"
            >{{ t("cover.neverReleased", { date: dateText(contract.never_released_on) }) }}</span>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
