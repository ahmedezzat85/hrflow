<script setup lang="ts">
// Step 3 of the new contract (CON-1d, CON-2): one total or a price for each line, the currency and who pays.
import { computed, ref, useId } from "vue";

import type { ClientPage } from "@/clients/client";
import { t } from "@/i18n";
import SelectField from "@/shared/SelectField.vue";

import { moneyText } from "./contract";
import { amountText, cents, CURRENCIES, priced, splitTotal, type Draft } from "./newContract";

const props = defineProps<{ payers: { value: string; label: string }[]; billedTo: string | null;
  page?: ClientPage;
  /** A renewal (CON-6) names its lines itself: the keys of the draft are then not a site and a product. */
  named?: { key: string; site: string; product: string }[];
  hint?: string }>();
const draft = defineModel<Draft>("draft", { required: true });

const id = useId();
const split = ref(Object.keys(draft.value.amounts).length > 0);
const currencies = CURRENCIES.map((value) => ({ value, label: value }));
const now = computed(() => priced(draft.value));
const shares = computed(() => {
  const total = cents(draft.value.total);
  return total === null ? [] : splitTotal(total, draft.value.ticked.length).map(amountText);
});

const lines = computed(() => props.named ?? draft.value.ticked.map((key) => {
  const [site = "", product = ""] = key.split("|");
  return { key, site: props.page?.sites.find((one) => one.id === site)?.name ?? "",
    product: draft.value.names[product] };
}));

function pricing(way: Draft["pricing"]): void {
  if (way === draft.value.pricing) return;
  draft.value.pricing = way;
  draft.value.amounts = {};
  split.value = false;
}
/** A first change of one share keeps the others as they were shown. */
function typed(key: string, value: string): void {
  if (draft.value.pricing === "total" && !Object.keys(draft.value.amounts).length) {
    draft.value.ticked.forEach((one, n) => (draft.value.amounts[one] = shares.value[n] ?? ""));
  }
  draft.value.amounts[key] = value;
  if (Object.values(draft.value.amounts).every((one) => !one.trim())) draft.value.amounts = {};
}
</script>

<template>
  <div class="grid gap-4">
    <div>
      <h3 class="mb-2 font-semibold text-ink-strong">
        {{ t("newContract.price.how") }}
      </h3>
      <div
        class="card flex flex-wrap gap-1 p-1"
        role="group"
        :aria-label="t('newContract.price.how')"
      >
        <button
          v-for="way in (['total', 'per_line'] as const)"
          :key="way"
          type="button"
          :aria-pressed="draft.pricing === way"
          :class="['btn btn-quiet btn-row', draft.pricing === way && 'bg-brand-wash text-brand-ink']"
          @click="pricing(way)"
        >
          {{ t(`newContract.price.${way}`) }}
        </button>
      </div>
    </div>
    <div class="grid gap-4 sm:grid-cols-2">
      <div class="min-w-0">
        <label
          :for="`${id}-currency`"
          class="field-label"
        >{{ t("newContract.price.currency") }}</label>
        <SelectField
          :id="`${id}-currency`"
          v-model="draft.currency"
          :options="currencies"
        />
      </div>
      <div
        v-if="draft.pricing === 'total'"
        class="min-w-0"
      >
        <label
          :for="`${id}-total`"
          class="field-label"
        >{{ t("newContract.price.amount") }}</label>
        <input
          :id="`${id}-total`"
          v-model="draft.total"
          inputmode="decimal"
          maxlength="19"
          autocomplete="off"
          class="field"
        >
        <p
          v-if="hint"
          class="mt-1 text-sm text-ink-muted"
        >
          {{ hint }}
        </p>
        <button
          v-if="lines.length"
          type="button"
          class="link text-sm"
          @click="split = !split"
        >
          {{ t(split ? "newContract.price.hide" : "newContract.price.show") }}
        </button>
      </div>
    </div>
    <p
      v-if="draft.pricing === 'per_line'"
      class="text-sm text-ink-muted"
    >
      {{ t("newContract.price.beforeTax") }}
    </p>
    <ul
      v-if="draft.pricing === 'per_line' || split"
      class="grid gap-2"
    >
      <li
        v-for="(line, n) in lines"
        :key="line.key"
        class="flex flex-wrap items-center justify-between gap-2"
      >
        <label
          :for="`${id}-line-${n}`"
          class="min-w-0 flex-1 basis-48 text-sm wrap-anywhere"
        >
          <bdi class="block font-semibold">{{ line.site }}</bdi>
          <bdi class="text-ink-muted">{{ line.product }}</bdi>
        </label>
        <input
          :id="`${id}-line-${n}`"
          :value="draft.amounts[line.key] ?? (draft.pricing === 'total' ? shares[n] : '')"
          inputmode="decimal"
          maxlength="19"
          autocomplete="off"
          class="field w-44"
          @input="typed(line.key, ($event.target as HTMLInputElement).value)"
        >
      </li>
    </ul>
    <p
      v-if="draft.pricing === 'per_line' && now.shown !== null"
      role="status"
      class="text-sm"
    >
      {{ t("newContract.price.sum", { total: moneyText(amountText(now.shown), draft.currency) }) }}
    </p>
    <div>
      <label
        :for="`${id}-payer`"
        class="field-label"
      >{{ t("newContract.price.billedTo") }}</label>
      <SelectField
        :id="`${id}-payer`"
        :model-value="billedTo ?? ''"
        :options="payers"
        :placeholder="t('newContract.price.choose')"
        @update:model-value="draft.billedTo = $event"
      />
      <p
        v-if="!billedTo"
        class="mt-1 text-sm text-ink-muted"
      >
        {{ t("newContract.price.differ") }}
      </p>
    </div>
  </div>
</template>
