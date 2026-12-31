<script setup lang="ts">
// The price of one hour of work no contract covers, one for each currency (PAY-1). Set by a support manager.
import { onMounted, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import ErrorState from "@/shared/states/ErrorState.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moment } from "./ticket/ticket";

type Rate = components["schemas"]["HourlyRate"];

const rates = ref<Rate[]>([]);
const failed = ref(false);
const changing = ref("");
const typed = ref("");
const saving = ref(false);
const problem = ref(false);

async function load(): Promise<void> {
  failed.value = false;
  try {
    const { data } = await api.GET("/api/contracts/hourly-rates");
    if (data) rates.value = data.rates;
    else failed.value = true;
  } catch {
    failed.value = true;
  }
}
onMounted(load);

function change(rate: Rate): void {
  changing.value = rate.currency;
  typed.value = rate.rate ?? "";
  problem.value = false;
}

async function save(rate: Rate): Promise<void> {
  if (!(Number(typed.value) > 0)) return;
  saving.value = true;
  problem.value = false;
  try {
    const { data } = await api.PUT("/api/contracts/hourly-rates/{currency}", {
      params: { path: { currency: rate.currency } }, body: { rate: String(typed.value), version: rate.version } });
    if (data) {
      rates.value = data.rates;
      changing.value = "";
    } else {
      problem.value = true;
      await load();
    }
  } catch {
    problem.value = true;
  }
  saving.value = false;
}
</script>

<template>
  <section
    class="flex flex-col gap-3"
    data-testid="paid-hours"
  >
    <h2 class="card-title">
      {{ t("price.hoursCard.title") }}
    </h2>
    <p class="text-md">
      {{ t("price.hoursCard.text") }}
    </p>
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <div
      v-else
      class="card overflow-x-auto"
    >
      <table class="w-full">
        <thead>
          <tr class="border-b border-fv-line">
            <th
              v-for="head in [t('price.hoursCard.currency'), t('price.hoursCard.rate'), t('price.hoursCard.setBy')]"
              :key="head"
              scope="col"
              class="table-head first:pl-4"
            >
              {{ head }}
            </th>
            <td />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="rate in rates"
            :key="rate.currency"
            class="border-b border-fv-line text-md last:border-b-0"
          >
            <th
              scope="row"
              class="py-3 pl-4 text-left"
            >
              {{ rate.currency }}
            </th>
            <td class="px-3 py-3">
              <input
                v-if="changing === rate.currency"
                v-model="typed"
                type="number"
                min="0.01"
                step="0.01"
                class="field max-w-40"
                :aria-label="`${t('price.hoursCard.rate')} ${rate.currency}`"
                @keydown.enter="save(rate)"
              >
              <span v-else>{{ rate.rate ? new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 }).format(Number(rate.rate)) : t("price.hoursCard.notSet") }}</span>
            </td>
            <td class="px-3 py-3">
              <bdi v-if="rate.set_at">{{ rate.set_by }}, {{ moment(rate.set_at) }}</bdi>
            </td>
            <td class="px-3 py-2 text-right">
              <SaveButton
                v-if="changing === rate.currency"
                primary
                :disabled="saving"
                @click="save(rate)"
              >
                {{ t("price.hoursCard.save") }}
              </SaveButton>
              <button
                v-else
                type="button"
                class="btn btn-outline"
                @click="change(rate)"
              >
                {{ t("price.hoursCard.change") }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p
      v-if="problem"
      class="text-md text-danger"
      role="alert"
    >
      {{ t("price.hoursCard.failed") }}
    </p>
    <p class="text-xs text-ink-muted">
      {{ t("price.hoursCard.note") }}
    </p>
  </section>
</template>
