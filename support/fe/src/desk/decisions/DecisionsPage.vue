<script setup lang="ts">
// "Decisions and unpaid" (PAY-2): what waits for a manager, what is overdue, and what is still owed. The backend sends
// each person their own part.
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { dateText } from "@/clients/products";
import { t, type TextKey } from "@/i18n";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { span } from "../deadline";
import { money } from "../ticket/offers";
import { moment } from "../ticket/ticket";
import type { MoneyAsk } from "./money";
import MoneyDialog from "./MoneyDialog.vue";

type Found = components["schemas"]["DeskDecisions"];
type Waiting = components["schemas"]["WaitingRow"];
type Unpaid = components["schemas"]["UnpaidRow"];

const found = ref<Found | null>(null);
const failed = ref(false);
const problem = ref("");
const dialog = ref<InstanceType<typeof MoneyDialog> | null>(null);

async function load(): Promise<void> {
  failed.value = false;
  try {
    const { data } = await api.GET("/api/desk/decisions");
    if (data) found.value = data;
    else failed.value = true;
  } catch {
    failed.value = true;
  }
}
onMounted(load);

const amount = (row: { amount: string | null; currency: string | null }) =>
  (row.amount && row.currency ? money(row.amount, row.currency) : "");
const age = (since: string) => t("money.page.days",
  { days: String(Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 86_400_000))) });
const totals = computed(() => (found.value?.waived_totals ?? []).map((one) => money(one.amount, one.currency))
  .join(" · "));
const cards = computed(() => {
  const data = found.value!;
  return [
    ...(data.may_release ? [{ key: "waiting", value: String(data.waiting.length), note: "" }] : []),
    { key: "overdue", value: String(data.overdue.length), note: "" },
    ...(data.unpaid ? [{ key: "unpaid", value: String(data.unpaid.length), note: "" }] : []),
    ...(data.waived ? [{ key: "waived", value: String(data.waived.length), note: totals.value }] : []),
  ];
});

function decide(row: Waiting): void {
  const base = { ticketId: row.ticket_id, number: row.number, client: row.client_name, amount: row.amount,
    currency: row.currency };
  const ask: MoneyAsk = row.kind === "release"
    ? { ...base, mode: "decide", offerId: row.offer_id, requestId: row.request_id ?? "", by: row.asked_by,
        why: row.reason, owes: row.owes, trusted: row.trusted }
    : { ...base, mode: "reversal", chargeId: row.charge_id ?? "", worked: row.worked_seconds };
  void dialog.value?.open(ask);
}
const waive = (row: Unpaid) => dialog.value?.open({ mode: "waive", ticketId: row.ticket_id, number: row.number,
  chargeId: row.charge_id!, amount: row.amount, currency: row.currency });
// A job to be priced can be waived once nobody works on it any more.
const mayWaive = (row: Unpaid) => found.value?.may_waive && !!row.charge_id && row.money !== "part_paid"
  && (row.priced || row.closed);
const mayInvoice = (row: Unpaid) => found.value?.may_ask_invoice && !!row.charge_id && row.money === "not_asked"
  && row.closed;

async function invoice(row: Unpaid): Promise<void> {
  problem.value = "";
  try {
    const { data } = await api.POST("/api/desk/tickets/{ticket_id}/charges/{charge_id}/invoice",
      { params: { path: { ticket_id: row.ticket_id, charge_id: row.charge_id! } } });
    if (!data) problem.value = t("ticketLife.refused.failed");
  } catch {
    problem.value = t("ticketLife.refused.failed");
  }
  await load();
}

const CELL = "block min-w-0 break-words py-0.5 md:table-cell md:px-3 md:py-3 md:align-top md:first:pl-4 md:last:pr-4";
const ROW = "flex flex-col border-b border-fv-line px-4 py-3 last:border-b-0 md:table-row md:p-0";
const TABLE = "block w-full border-collapse text-left text-md md:table";
const HEAD = "sr-only md:not-sr-only md:table-header-group";
const link = (id: string) => ({ name: "desk-ticket", params: { id } });
</script>

<template>
  <ErrorState
    v-if="failed"
    @retry="load"
  />
  <LoadingState v-else-if="!found" />
  <div
    v-else
    class="flex flex-col gap-6"
    data-testid="decisions-page"
  >
    <p class="text-ink-muted">
      {{ t("money.page.text") }}
    </p>
    <dl class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div
        v-for="card in cards"
        :key="card.key"
        class="card p-4"
      >
        <dt class="text-sm text-ink-muted">
          {{ t(`money.page.cards.${card.key}` as TextKey) }}
        </dt>
        <dd class="text-2xl font-semibold text-ink-strong">
          {{ card.value }}
        </dd>
        <dd
          v-if="card.note"
          class="text-sm text-ink-muted"
        >
          {{ card.note }}
        </dd>
      </div>
    </dl>
    <p
      v-if="problem"
      class="text-md text-danger"
      role="alert"
    >
      {{ problem }}
    </p>

    <section
      v-if="found.may_release"
      class="flex flex-col gap-2"
      data-testid="waiting"
    >
      <h2 class="card-title">
        {{ t("money.page.cards.waiting") }}
      </h2>
      <p
        v-if="!found.waiting.length"
        class="card p-4 text-md text-ink-muted"
      >
        {{ t("money.page.none.waiting") }}
      </p>
      <div
        v-else
        class="card overflow-hidden"
      >
        <table :class="TABLE">
          <thead :class="HEAD">
            <tr>
              <th
                v-for="head in ['ticket', 'client', 'amount', 'since']"
                :key="head"
                scope="col"
                class="table-head first:pl-4"
              >
                {{ t(`money.page.head.${head}` as TextKey) }}
              </th>
              <td />
            </tr>
          </thead>
          <tbody class="block md:table-row-group">
            <tr
              v-for="row in found.waiting"
              :key="`${row.kind}-${row.offer_id}`"
              :class="ROW"
            >
              <td :class="CELL">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="link"
                >
                  {{ row.number }}
                </RouterLink>
              </td>
              <td :class="CELL">
                <span class="block font-semibold text-ink-strong"><bdi>{{ row.client_name }}</bdi></span>
                <span class="text-sm text-ink-muted">{{ t(`money.page.kind.${row.kind}` as TextKey) }}</span>
              </td>
              <td :class="CELL">
                {{ amount(row) }}
              </td>
              <td :class="CELL">
                <span class="block">{{ row.kind === "release"
                  ? t("money.page.askedBy", { name: row.asked_by ?? t("ticketLife.someone") })
                  : t("money.page.finance") }}</span>
                <span class="text-sm text-ink-muted">{{ moment(row.at) }}</span>
              </td>
              <td :class="[CELL, 'md:text-right']">
                <button
                  type="button"
                  class="btn btn-fill"
                  @click="decide(row)"
                >
                  {{ t("money.decideButton") }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section
      class="flex flex-col gap-2"
      data-testid="overdue"
    >
      <h2 class="card-title">
        {{ t("money.page.cards.overdue") }}
      </h2>
      <p
        v-if="!found.overdue.length"
        class="card p-4 text-md text-ink-muted"
      >
        {{ t("money.page.none.overdue") }}
      </p>
      <div
        v-else
        class="card overflow-hidden"
      >
        <table :class="TABLE">
          <thead :class="HEAD">
            <tr>
              <th
                v-for="head in ['ticket', 'client', 'late', 'owner']"
                :key="head"
                scope="col"
                class="table-head first:pl-4"
              >
                {{ t(`money.page.head.${head}` as TextKey) }}
              </th>
              <td />
            </tr>
          </thead>
          <tbody class="block md:table-row-group">
            <tr
              v-for="row in found.overdue"
              :key="row.ticket_id"
              :class="ROW"
            >
              <td :class="CELL">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="link"
                >
                  {{ row.number }}
                </RouterLink>
              </td>
              <td :class="CELL">
                <span class="block font-semibold text-ink-strong"><bdi>{{ row.client_name }}</bdi></span>
                <span class="text-sm text-ink-muted"><bdi>{{ row.title }}</bdi></span>
              </td>
              <td :class="[CELL, 'text-danger']">
                {{ row.minutes === null ? "" : t("money.page.late", { time: span(Math.abs(row.minutes)),
                                                                      clock: t(`money.page.clock.${row.clock}` as TextKey) }) }}
              </td>
              <td :class="CELL">
                <bdi>{{ row.owner_name ?? t("money.page.nobody") }}</bdi>
              </td>
              <td :class="[CELL, 'md:text-right']">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="btn btn-outline"
                >
                  {{ t("money.page.reassign") }}
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section
      v-if="found.unpaid"
      class="flex flex-col gap-2"
      data-testid="unpaid"
    >
      <h2 class="card-title">
        {{ t("money.page.cards.unpaid") }}
      </h2>
      <p
        v-if="!found.unpaid.length"
        class="card p-4 text-md text-ink-muted"
      >
        {{ t("money.page.none.unpaid") }}
      </p>
      <div
        v-else
        class="card overflow-hidden"
      >
        <table :class="TABLE">
          <thead :class="HEAD">
            <tr>
              <th
                v-for="head in ['ticket', 'client', 'amount', 'why', 'age', 'settle']"
                :key="head"
                scope="col"
                class="table-head first:pl-4"
              >
                {{ t(`money.page.head.${head}` as TextKey) }}
              </th>
              <td />
            </tr>
          </thead>
          <tbody class="block md:table-row-group">
            <tr
              v-for="row in found.unpaid"
              :key="row.charge_id ?? row.ticket_id"
              :class="ROW"
            >
              <td :class="CELL">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="link"
                >
                  {{ row.number }}
                </RouterLink>
              </td>
              <td :class="CELL">
                <span class="block font-semibold text-ink-strong"><bdi>{{ row.client_name }}</bdi></span>
                <span class="text-sm text-ink-muted"><bdi>{{ row.owner_name ?? t("money.page.nobody") }}</bdi></span>
              </td>
              <td :class="CELL">
                {{ row.priced ? amount(row) : row.why === "to_confirm" ? "" : t("money.toBePriced") }}
              </td>
              <td :class="CELL">
                {{ t(`money.why.${row.why}` as TextKey) }}
              </td>
              <td :class="CELL">
                {{ age(row.since) }}
              </td>
              <td :class="[CELL, row.overdue && 'font-semibold text-danger']">
                {{ dateText(row.settle_by) }}
                <span
                  v-if="row.overdue"
                  class="block text-sm"
                >{{ t("money.page.pastDate") }}</span>
              </td>
              <td :class="[CELL, 'md:text-right']">
                <button
                  v-if="mayInvoice(row)"
                  type="button"
                  class="btn btn-outline"
                  @click="invoice(row)"
                >
                  {{ t("money.askFinance") }}
                </button>
                <button
                  v-if="mayWaive(row)"
                  type="button"
                  class="btn btn-outline"
                  @click="waive(row)"
                >
                  {{ t("money.waive.button") }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section
      v-if="found.waived"
      class="flex flex-col gap-2"
      data-testid="waived"
    >
      <h2 class="card-title">
        {{ t("money.page.cards.waived") }}
      </h2>
      <p
        v-if="!found.waived.length"
        class="card p-4 text-md text-ink-muted"
      >
        {{ t("money.page.none.waived") }}
      </p>
      <div
        v-else
        class="card overflow-hidden"
      >
        <table :class="TABLE">
          <thead :class="HEAD">
            <tr>
              <th
                v-for="head in ['ticket', 'client', 'amount', 'reason', 'by']"
                :key="head"
                scope="col"
                class="table-head first:pl-4"
              >
                {{ t(`money.page.head.${head}` as TextKey) }}
              </th>
            </tr>
          </thead>
          <tbody class="block md:table-row-group">
            <tr
              v-for="(row, at) in found.waived"
              :key="at"
              :class="ROW"
            >
              <td :class="CELL">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="link"
                >
                  {{ row.number }}
                </RouterLink>
              </td>
              <td :class="CELL">
                <bdi>{{ row.client_name }}</bdi>
              </td>
              <td :class="CELL">
                {{ amount(row) }}
              </td>
              <td :class="CELL">
                <span dir="auto">{{ row.reason }}</span>
              </td>
              <td :class="CELL">
                <bdi>{{ row.by }}</bdi>, {{ moment(row.at) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section
      class="flex flex-col gap-2"
      data-testid="not-our-work"
    >
      <h2 class="card-title">
        {{ t("money.page.notOurWork") }}
      </h2>
      <p
        v-if="!found.not_our_work.length"
        class="card p-4 text-md text-ink-muted"
      >
        {{ t("money.page.none.notOurWork") }}
      </p>
      <div
        v-else
        class="card overflow-hidden"
      >
        <table :class="TABLE">
          <thead :class="HEAD">
            <tr>
              <th
                v-for="head in ['ticket', 'client', 'reason', 'by']"
                :key="head"
                scope="col"
                class="table-head first:pl-4"
              >
                {{ t(`money.page.head.${head}` as TextKey) }}
              </th>
            </tr>
          </thead>
          <tbody class="block md:table-row-group">
            <tr
              v-for="row in found.not_our_work"
              :key="row.ticket_id"
              :class="ROW"
            >
              <td :class="CELL">
                <RouterLink
                  :to="link(row.ticket_id)"
                  class="link"
                >
                  {{ row.number }}
                </RouterLink>
              </td>
              <td :class="CELL">
                <bdi>{{ row.client_name }}</bdi>
              </td>
              <td :class="CELL">
                <span dir="auto">{{ row.reason }}</span>
              </td>
              <td :class="CELL">
                <bdi>{{ row.by }}</bdi>, {{ moment(row.at) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <MoneyDialog
      ref="dialog"
      @saved="load"
    />
  </div>
</template>
