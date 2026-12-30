<script setup lang="ts">
// Invoice and payment on a contract's page (BIL-3b): one block for each request Finance holds, its payments, and the
// reversed payments that wait for a manager's note. Nothing links to Finance.
import { computed, ref } from "vue";

import { t } from "@/i18n";
import { useSession } from "@/shared/session";

import { dateText, moneyText, type ContractPage } from "../contract";
import { openText, type Bill } from "./money";
import MoneyPills from "./MoneyPills.vue";
import NoteReversal from "./NoteReversal.vue";
import { sinceText } from "./billing";

const props = defineProps<{ contract: ContractPage }>();
// `changed`: the page is read again.
const emit = defineEmits<{ changed: [] }>();

const session = useSession();
const mayNote = computed(() => session.person?.permissions.has("contracts.cover.release") ?? false);
const dialog = ref<InstanceType<typeof NoteReversal> | null>(null);

const payments = computed(() => props.contract.bills.flatMap((bill) =>
  bill.payments.map((payment) => ({ ...payment, key: `${bill.request_id}-${payment.id}`, number: bill.number }))));
// With those of an invoice that was unlinked since (BIL-3d): a reversed payment stays in sight until noted.
const alerts = computed(() => [...props.contract.bills.flatMap((bill) => bill.alerts),
  ...(props.contract.closed_alerts ?? [])]);

function note(alert: Bill["alerts"][number]): void {
  void dialog.value?.open({ id: alert.id, version: alert.version,
    about: `${props.contract.client_name} · ${props.contract.number} · ${moneyText(alert.amount, alert.currency)}` });
}
</script>

<template>
  <div
    v-if="contract.money || alerts.length"
    class="grid gap-4"
    data-testid="contract-billing"
  >
    <div
      v-for="alert in alerts"
      :key="alert.id"
      class="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-fv-area-danger-bg p-4 text-fv-area-danger-ink"
    >
      <p class="font-semibold">
        {{ t("billing.reversedBanner", { amount: moneyText(alert.amount, alert.currency),
                                         day: alert.reversed_on ? dateText(alert.reversed_on, "long") : "—" }) }}
      </p>
      <button
        v-if="mayNote"
        type="button"
        class="btn btn-outline"
        @click="note(alert)"
      >
        {{ t("billing.note.button") }}
      </button>
    </div>

    <section
      class="card p-4"
      aria-labelledby="billing-heading"
    >
      <h3
        id="billing-heading"
        class="mb-2 font-semibold text-ink-strong"
      >
        {{ t("billing.heading") }}
      </h3>
      <MoneyPills
        v-if="!contract.bills.length && contract.money"
        :money="contract.money"
      />
      <ul class="divide-y divide-fv-line">
        <li
          v-for="bill in contract.bills"
          :key="bill.request_id"
          class="grid gap-1 py-2 first:pt-0 last:pb-0"
          data-testid="bill"
        >
          <p class="font-semibold text-ink-strong wrap-anywhere">
            <bdi>{{ bill.number ?? sinceText(bill.asked_on) }}</bdi>
            <span class="font-normal text-ink-muted"> · <bdi>{{ t("contractPage.billedTo", { name: bill.billed_to_name }) }}</bdi></span>
          </p>
          <MoneyPills :money="bill.money" />
          <p
            v-if="bill.link_number && bill.number === null"
            class="text-sm"
          >
            <bdi>{{ t("billing.link.waiting", { number: bill.link_number }) }}</bdi>
          </p>
          <p
            v-if="bill.total !== null"
            class="text-sm"
          >
            {{ t("billing.amounts", { total: moneyText(bill.total, bill.currency),
                                      paid: moneyText(bill.paid ?? "0", bill.currency),
                                      open: openText(bill.open, bill.currency) }) }}
            <template v-if="bill.withheld && /[1-9]/.test(bill.withheld)">
              · {{ t("billing.withheld", { amount: moneyText(bill.withheld, bill.currency) }) }}
            </template>
          </p>
          <p
            v-if="bill.previous_numbers.length"
            class="text-sm text-ink-muted wrap-anywhere"
          >
            {{ t("billing.replaced", { numbers: bill.previous_numbers.join(", ") }) }}
          </p>
        </li>
      </ul>
    </section>

    <section
      v-if="payments.length"
      class="card overflow-x-auto p-4"
      aria-labelledby="payments-heading"
    >
      <h3
        id="payments-heading"
        class="mb-2 font-semibold text-ink-strong"
      >
        {{ t("billing.payments") }}
      </h3>
      <table class="w-full text-left text-text">
        <thead>
          <tr class="border-b border-fv-line">
            <th class="table-head">
              {{ t("billing.date") }}
            </th>
            <th class="table-head">
              {{ t("billing.amount") }}
            </th>
            <th class="table-head">
              {{ t("billing.recordedBy") }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="payment in payments"
            :key="payment.key"
            class="border-b border-fv-line align-top last:border-b-0"
          >
            <td class="px-3 py-2">
              {{ dateText(payment.date) }}
            </td>
            <td class="px-3 py-2">
              <span :class="{ 'line-through': payment.reversed }">{{ moneyText(payment.amount, payment.currency) }}</span>
              <span class="block text-sm text-ink-muted">{{ t(`billing.paidBy.${payment.paid_by}`) }}</span>
              <span
                v-if="/[1-9]/.test(payment.withheld)"
                class="block text-sm text-ink-muted"
              >{{ t("billing.withheld", { amount: moneyText(payment.withheld, payment.currency) }) }}</span>
              <span
                v-if="payment.reversed"
                class="block text-sm font-semibold text-danger"
              >{{ t("billing.reversedBy", { day: payment.reversed_on ? dateText(payment.reversed_on) : "—",
                                            name: payment.reversed_by || t("billing.again.finance") }) }}</span>
            </td>
            <td class="px-3 py-2 wrap-anywhere">
              <bdi>{{ payment.recorded_by }}</bdi>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
    <NoteReversal
      v-if="mayNote"
      ref="dialog"
      @tried="emit('changed')"
    />
  </div>
</template>
