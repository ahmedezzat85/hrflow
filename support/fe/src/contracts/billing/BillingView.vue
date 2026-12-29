<script setup lang="ts">
// Billing requests (BIL-1b): the refused requests (BIL-2b), the contracts that can be asked for, and the requests
// Finance has not answered. The payment columns come with BIL-3b.
import { computed, nextTick, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import ClientInitials from "@/clients/ClientInitials.vue";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { dateText, moneyText } from "../contract";
import AskInvoice from "./AskInvoice.vue";
import { sinceText, type BillingRow, type Target } from "./billing";
import SendAgain from "./SendAgain.vue";

const session = useSession();
const mayAsk = computed(() => session.person?.permissions.has("contracts.billing.request") ?? false);

const listed = ref<components["schemas"]["BillingList"] | null>(null);
const failed = ref(false);
const done = ref<(Target & { again?: boolean }) | null>(null);
const dialog = ref<InstanceType<typeof AskInvoice> | null>(null);
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  let found: components["schemas"]["BillingList"] | undefined;
  try {
    found = (await api.GET("/api/billing")).data;
  } catch {
    found = undefined;
  }
  if (mine !== asked) return;
  if (found) listed.value = found;
  else failed.value = true;
}
onMounted(read);

function ask(row: BillingRow): void {
  done.value = null;
  dialog.value?.open({ id: row.agreement_id, number: row.number, client: row.client_name });
}

const refusal = ref<InstanceType<typeof SendAgain> | null>(null);
function seeWhy(row: BillingRow): void {
  done.value = null;
  refusal.value?.open({ id: row.agreement_id, number: row.number, client: row.client_name,
    requestId: row.request_id! });
}

const banner = ref<HTMLElement | null>(null);
// The button that was pressed is gone, or will be once the list is read again: the focus goes to what was done.
async function asking(target: Target & { again?: boolean }): Promise<void> {
  done.value = target;
  await nextTick();
  banner.value?.focus();
}

const HEADS = ["client", "billedTo", "askedFor", "invoice"] as const;
const CELL = "block min-w-0 break-words py-1 md:table-cell md:px-3 md:py-3 md:align-middle md:first:pl-4 md:last:pr-4";
</script>

<template>
  <p class="mb-4 text-ink-muted">
    {{ t("billing.text") }}
  </p>
  <div role="status">
    <div
      v-if="done"
      ref="banner"
      tabindex="-1"
      class="mb-4 rounded-lg bg-fv-area-green-bg p-4 text-fv-area-green-ink wrap-anywhere"
    >
      <p class="font-semibold">
        {{ t(done.again ? "billing.sentAgain" : "billing.done") }}
      </p>
      <p class="text-sm">
        {{ t("billing.doneText", { number: done.number, client: done.client }) }}
      </p>
    </div>
  </div>
  <ErrorState
    v-if="failed"
    @retry="read()"
  />
  <LoadingState v-else-if="!listed" />
  <EmptyState
    v-else-if="!listed.rows.length"
    :title="t('billing.empty')"
    :text="t('billing.emptyText')"
  />
  <div
    v-else
    class="card overflow-hidden"
  >
    <table
      role="table"
      :aria-label="t('menu.billing')"
      class="block w-full border-collapse text-left text-text md:table md:table-fixed"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="head in HEADS"
            :key="head"
            role="columnheader"
            scope="col"
            class="table-head first:pl-4"
          >
            {{ t(`billing.${head}`) }}
          </th>
          <th
            role="columnheader"
            scope="col"
            class="table-head md:w-48"
          >
            <span class="sr-only">{{ t("billing.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="row in listed.rows"
          :key="row.request_id ?? row.agreement_id"
          role="row"
          class="block border-b border-fv-line px-4 py-3 last:border-b-0 md:table-row md:p-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold']"
          >
            <span class="flex items-center gap-3">
              <ClientInitials
                :id="row.client_id"
                :name="row.client_name"
              />
              <span class="min-w-0 wrap-anywhere">
                <bdi class="block">{{ row.client_name }}</bdi>
                <span class="block text-sm font-normal text-ink-muted">{{ row.number }}</span>
                <span
                  v-if="row.ended_on.length"
                  class="block text-sm font-normal text-fv-area-ochre-ink"
                >{{ t("billing.endedOn", { days: row.ended_on.map((day) => dateText(day)).join(", ") }) }}</span>
              </span>
            </span>
          </th>
          <td
            role="cell"
            :class="CELL"
          >
            <span class="md:hidden">{{ `${t("billing.billedTo")}: ` }}</span>
            <bdi>{{ row.billed_to_id === row.client_id ? t("billing.theClient") : row.billed_to_name }}</bdi>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span class="md:hidden">{{ `${t("billing.askedFor")}: ` }}</span>{{ moneyText(row.total, row.currency) }}
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span class="md:hidden">{{ `${t("billing.invoice")}: ` }}</span>
            <span class="pill border border-fv-line text-ink-muted">{{ t("billing.none") }}</span>
            <span
              v-if="row.refused"
              class="mt-1 block text-sm font-semibold text-danger"
            >{{ t("billing.refused") }}</span>
            <span
              v-if="row.asked_on"
              class="mt-1 block text-sm text-ink-muted"
            >{{ sinceText(row.asked_on) }}</span>
          </td>
          <td
            role="cell"
            :class="[CELL, 'max-md:pt-2 md:text-right']"
          >
            <button
              v-if="row.refused"
              type="button"
              class="btn btn-fill btn-row"
              :aria-label="t('billing.seeWhyFor', { number: row.number, client: row.client_name })"
              @click="seeWhy(row)"
            >
              {{ t("billing.seeWhy") }}
            </button>
            <button
              v-else-if="!row.request_id && mayAsk"
              type="button"
              class="btn btn-fill btn-row"
              :aria-label="t('billing.askFor', { number: row.number, client: row.client_name })"
              @click="ask(row)"
            >
              {{ t("billing.ask.button") }}
            </button>
            <RouterLink
              v-else
              :to="{ name: 'contracts-contract', params: { id: row.agreement_id } }"
              class="btn btn-outline btn-row"
              :aria-label="t('billing.openFor', { number: row.number, client: row.client_name })"
            >
              {{ t("billing.open") }}
            </RouterLink>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p
    v-if="listed && listed.total > listed.rows.length"
    class="mt-2 text-sm text-ink-muted"
  >
    {{ t("billing.more", { shown: String(listed.rows.length), total: String(listed.total) }) }}
  </p>
  <AskInvoice
    ref="dialog"
    @tried="read()"
    @asked="asking($event)"
  />
  <SendAgain
    ref="refusal"
    @tried="read()"
    @sent-again="asking({ ...$event, again: true })"
  />
</template>
