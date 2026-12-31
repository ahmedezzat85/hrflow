<script setup lang="ts">
// Trusted clients (PAY-2): work may start before payment, up to this unpaid amount. Set by a support manager, with a
// reason.
import { onMounted, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { Chosen } from "@/clients/client";
import ClientSearchBox from "@/clients/ClientSearchBox.vue";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";

import { money } from "./ticket/offers";
import { moment } from "./ticket/ticket";

type Found = components["schemas"]["TrustedClients"];
type Row = components["schemas"]["TrustedClient"];

const uid = useId();
const found = ref<Found | null>(null);
const failed = ref(false);
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const client = ref<{ id: string; name: string } | null>(null);
const before = ref<Row | null>(null);
const currency = ref("EGP");
const limit = ref("");
const reason = ref("");
const saving = ref(false);
const problem = ref("");

async function load(): Promise<void> {
  failed.value = false;
  try {
    const { data } = await api.GET("/api/desk/trusted-clients");
    if (data) found.value = data;
    else failed.value = true;
  } catch {
    failed.value = true;
  }
}
onMounted(load);

async function open(row: Row | null): Promise<void> {
  before.value = row;
  client.value = row ? { id: row.client_id, name: row.client_name } : null;
  currency.value = row?.currency ?? "EGP";
  limit.value = row?.limit ?? "";
  reason.value = problem.value = "";
  await dialog.value?.open();
}
const choose = (chosen: Pick<Chosen, "id" | "name">) => (client.value = { id: chosen.id, name: chosen.name });

async function save(): Promise<void> {
  problem.value = "";
  if (!client.value) return void (problem.value = t("money.trusted.needClient"));
  if (limit.value === "" || !(Number(limit.value) >= 0)) return void (problem.value = t("price.refused.price"));
  if (!reason.value.trim()) return void (problem.value = t("money.refused.reason"));
  const same = found.value?.rows.find((r) => r.client_id === client.value!.id && r.currency === currency.value);
  saving.value = true;
  try {
    const { data } = await api.PUT("/api/desk/trusted-clients/{client_id}/{currency}", {
      params: { path: { client_id: client.value.id, currency: currency.value } },
      body: { limit: String(limit.value), reason: reason.value.trim(),
              version: (before.value ?? same)?.version ?? 0 } });
    if (data) {
      found.value = data;
      dialog.value?.close();
    } else {
      problem.value = t("money.trusted.failed");
      await load();
    }
  } catch {
    problem.value = t("ticketLife.refused.failed");
  }
  saving.value = false;
}
const share = (row: Row) => (Number(row.limit) > 0 ? Math.min(Number(row.used ?? 0), Number(row.limit)) : 0);
</script>

<template>
  <section
    class="flex flex-col gap-3"
    data-testid="trusted-clients"
  >
    <div class="flex flex-wrap items-center gap-3">
      <div class="grow">
        <h2 class="card-title">
          {{ t("money.trusted.title") }}
        </h2>
        <p class="text-md">
          {{ t("money.trusted.text") }}
        </p>
      </div>
      <button
        type="button"
        class="btn btn-outline"
        @click="open(null)"
      >
        {{ t("money.trusted.add") }}
      </button>
    </div>
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <p
      v-else-if="found && !found.rows.length"
      class="card p-4 text-md text-ink-muted"
    >
      {{ t("money.trusted.none") }}
    </p>
    <div
      v-else-if="found"
      class="card overflow-x-auto"
    >
      <table class="w-full text-md">
        <thead>
          <tr class="border-b border-fv-line">
            <th
              v-for="head in (['client', 'limit', 'used', 'setBy'] as const)"
              :key="head"
              scope="col"
              class="table-head first:pl-4"
            >
              {{ t(`money.trusted.head.${head}`) }}
            </th>
            <td />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in found.rows"
            :key="`${row.client_id}-${row.currency}`"
            class="border-b border-fv-line last:border-b-0"
          >
            <th
              scope="row"
              class="py-3 pl-4 text-left"
            >
              <bdi>{{ row.client_name }}</bdi>
            </th>
            <td class="px-3 py-3 whitespace-nowrap">
              {{ money(row.limit, row.currency) }}
            </td>
            <td class="px-3 py-3">
              <template v-if="row.used !== null">
                <span class="block whitespace-nowrap">{{ t("money.trusted.of",
                                                           { used: money(row.used, row.currency), limit: money(row.limit, row.currency) }) }}</span>
                <div
                  class="mt-1 h-2 w-full max-w-48 overflow-hidden rounded-full bg-fv-canvas"
                  role="progressbar"
                  :aria-label="t('money.trusted.head.used')"
                  aria-valuemin="0"
                  :aria-valuemax="Number(row.limit)"
                  :aria-valuenow="share(row)"
                >
                  <div
                    class="h-full rounded-full bg-brand"
                    :style="{ width: `${Number(row.limit) > 0 ? (share(row) / Number(row.limit)) * 100 : 0}%` }"
                  />
                </div>
              </template>
            </td>
            <td class="px-3 py-3">
              <bdi>{{ row.set_by }}</bdi>, {{ moment(row.set_at) }}
            </td>
            <td class="px-3 py-2 text-right">
              <button
                type="button"
                class="btn btn-outline"
                @click="open(row)"
              >
                {{ t("money.trusted.change") }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="text-xs text-ink-muted">
      {{ t("money.trusted.note") }}
    </p>

    <AppDialog
      ref="dialog"
      icon="clients"
      :locked="saving"
      :title="t('money.trusted.dialog')"
      :text="client?.name ?? t('money.trusted.text')"
    >
      <div
        class="flex flex-col gap-4"
        data-testid="limit-dialog"
      >
        <NotSaved
          v-if="problem"
          :key="problem"
          :title="t('ticketLife.notSaved')"
          :text="problem"
        />
        <ClientSearchBox
          v-if="!before"
          focus
          @choose="choose"
        />
        <div v-if="!before">
          <label
            :for="`${uid}-currency`"
            class="field-label"
          >{{ t("price.currency") }}</label>
          <SelectField
            :id="`${uid}-currency`"
            v-model="currency"
            :options="(found?.currencies ?? []).map((c) => ({ value: c, label: c }))"
          />
        </div>
        <div>
          <label
            :for="`${uid}-limit`"
            class="field-label"
          >{{ t("money.trusted.limit", { currency }) }}</label>
          <input
            :id="`${uid}-limit`"
            v-model="limit"
            type="number"
            min="0"
            step="0.01"
            class="field"
            required
          >
        </div>
        <div>
          <label
            :for="`${uid}-reason`"
            class="field-label"
          >{{ t("money.trusted.why") }}</label>
          <textarea
            :id="`${uid}-reason`"
            v-model="reason"
            class="field"
            rows="3"
            maxlength="2000"
            required
          />
          <p class="text-xs text-ink-muted">
            {{ t("ticket.noPatient") }}
          </p>
        </div>
        <p
          v-if="before?.used !== null && before?.used !== undefined"
          class="rounded-lg bg-info-soft p-3 text-md text-info"
        >
          {{ t("money.trusted.usedNow", { used: money(before.used, before.currency) }) }}
        </p>
      </div>
      <template #buttons>
        <button
          type="button"
          class="btn btn-outline"
          :disabled="saving"
          @click="dialog?.close()"
        >
          {{ t("ticket.cancel") }}
        </button>
        <SaveButton
          primary
          :disabled="saving"
          @click="save"
        >
          {{ t("money.trusted.save") }}
        </SaveButton>
      </template>
    </AppDialog>
  </section>
</template>
