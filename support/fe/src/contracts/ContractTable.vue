<script setup lang="ts">
// One row for each contract: the contract list, and the lists behind the dashboard's numbers.
import { RouterLink } from "vue-router";

import ClientInitials from "@/clients/ClientInitials.vue";
import { t } from "@/i18n";

import { INVOICE_CHIP, invoiceText, PAYMENT_CHIP, paymentText } from "./billing/money";
import { dateText, moneyText, siteSummary, STATUS_CHIP, type ListRow, type Status } from "./contract";
import CoverState from "./CoverState.vue";

// `peek`: what a click on the client's name does instead of going to the contract's page (the list's quick view).
withDefaults(defineProps<{
  rows: ListRow[];
  peek?: (event: MouseEvent, row: ListRow, go: (event: MouseEvent) => unknown) => void;
}>(), { peek: (event: MouseEvent, _row: ListRow, go: (event: MouseEvent) => unknown) => void go(event) });
</script>

<template>
  <div class="card overflow-hidden">
    <table class="w-full text-left text-text xl:table-fixed">
      <thead class="max-xl:sr-only">
        <tr class="border-b border-fv-line">
          <th class="table-head w-[24%] pl-4">
            {{ t("contractList.contract") }}
          </th>
          <th class="table-head w-[16%]">
            {{ t("contractList.products") }}
          </th>
          <th class="table-head w-[18%]">
            {{ t("contractList.cover") }}
          </th>
          <th class="table-head">
            {{ t("contractList.ends") }}
          </th>
          <th class="table-head w-[13%]">
            {{ t("contractList.total") }}
          </th>
          <th class="table-head w-[10%]">
            {{ t("billing.invoice") }}
          </th>
          <th class="table-head w-[11%]">
            {{ t("billing.payment") }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="row.id"
          class="border-b border-fv-line align-top last:border-b-0 max-xl:block max-xl:px-4 max-xl:py-3"
        >
          <td class="px-3 py-3 pl-4 max-xl:block max-xl:p-0">
            <span class="flex items-start gap-3">
              <ClientInitials
                :id="row.client_id"
                :name="row.client_name"
                class="max-md:hidden"
              />
              <span class="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 wrap-break-word xl:block">
                <RouterLink
                  v-slot="{ href, navigate }"
                  :to="{ name: 'contracts-contract', params: { id: row.id } }"
                  custom
                >
                  <a
                    :href="href"
                    class="link font-semibold xl:block"
                    :aria-describedby="`number-${row.id}`"
                    @click="peek($event, row, navigate)"
                  >
                    <bdi>{{ row.client_name }}</bdi>
                  </a>
                </RouterLink>
                <span class="order-last block w-full text-sm text-ink-muted">
                  <span
                    :id="`number-${row.id}`"
                    class="font-semibold"
                  >{{ row.number }}</span> · <bdi>{{ siteSummary(row.sites) }}</bdi>
                </span>
                <span :class="['pill inline-block xl:mt-1', STATUS_CHIP[row.status as Status]]">
                  {{ t(`contractList.status.${row.status as Status}`) }}
                </span>
              </span>
            </span>
          </td>
          <td class="px-3 py-3 wrap-break-word max-xl:hidden">
            <template v-if="row.products.length">
              <bdi class="line-clamp-2">{{ row.products[0] }}</bdi>
              <span
                v-if="row.products.length > 1"
                class="block text-sm text-ink-muted"
              >{{ t("contractList.more", { count: String(row.products.length - 1) }) }}</span>
            </template>
            <span
              v-else
              class="text-ink-muted"
            >{{ t("contractList.noProducts") }}</span>
          </td>
          <td class="px-3 py-3 max-xl:block max-xl:px-0 max-xl:py-1">
            <CoverState :cover="row.cover" />
          </td>
          <td class="px-3 py-3 max-xl:inline max-xl:p-0 max-xl:text-sm max-xl:text-ink-muted">
            <template v-if="row.end_date">
              <span class="xl:hidden">{{ t("contractList.endsOn", { date: dateText(row.end_date) }) }}</span>
              <span class="max-xl:hidden">{{ dateText(row.end_date) }}</span>
            </template>
            <template v-else>
              {{ t("contractList.noDate") }}
            </template>
          </td>
          <td class="px-3 py-3 max-xl:inline max-xl:p-0 max-xl:text-sm max-xl:text-ink-muted">
            <span class="xl:hidden"> · </span>
            <template v-if="row.total !== null">
              <span class="wrap-anywhere">{{ moneyText(row.total, row.currency) }}</span>{{ " " }}
              <span class="text-ink-muted xl:block md:text-sm">{{ t("contractList.beforeTax") }}</span>
            </template>
            <span
              v-else
              class="text-ink-muted"
            >{{ t("contractList.notPriced") }}</span>
          </td>
          <td class="px-3 py-3 max-xl:mr-3 max-xl:inline-block max-xl:p-0 max-xl:py-1">
            <template v-if="row.money">
              <span class="text-sm text-ink-muted xl:hidden">{{ `${t("billing.invoice")}: ` }}</span>
              <span :class="['pill', INVOICE_CHIP[row.money.invoice]]">{{ invoiceText(row.money.invoice) }}</span>
            </template>
            <span
              v-else
              class="text-ink-muted max-xl:hidden"
            >—</span>
          </td>
          <td class="px-3 py-3 max-xl:inline-block max-xl:p-0 max-xl:py-1">
            <template v-if="row.money">
              <span class="text-sm text-ink-muted xl:hidden">{{ `${t("billing.payment")}: ` }}</span>
              <span :class="['pill', PAYMENT_CHIP[row.money.payment]]">{{ paymentText(row.money.payment) }}</span>
              <span
                v-if="row.money.reversed"
                class="block text-sm font-semibold text-danger"
              >{{ t("billing.reversed") }}</span>
            </template>
            <span
              v-else
              class="text-ink-muted max-xl:hidden"
            >—</span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
