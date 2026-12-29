<script setup lang="ts">
// Step 5 of the new contract (CON-1d): what will be saved; after "Save as a deal", who follows it and when.
import { computed, onMounted, ref, useId } from "vue";

import { api } from "@/api/client";
import type { ClientPage } from "@/clients/client";
import { t } from "@/i18n";
import SelectField from "@/shared/SelectField.vue";

import { moneyText, periodText } from "./contract";
import { amountText, priced, type Draft } from "./newContract";

const props = defineProps<{ draft: Draft; page: ClientPage; billedName: string | null; asking: boolean;
  /** Saving a deal again. `own`: its lines that start on a day of their own, which the period does not say. */
  editing?: boolean; own?: string[] }>();
const owner = defineModel<string>("owner", { required: true });
const followUp = defineModel<string>("followUp", { required: true });

const id = useId();
const owners = ref<{ value: string; label: string }[]>([]);
const failed = ref(false);
onMounted(async () => {
  const { data } = await api.GET("/api/agreements/owners").catch(() => ({ data: undefined }));
  failed.value = !data;
  if (!data) return;
  owners.value = data.people.map((person) => ({ value: person.id, label: person.name }));
  owner.value ||= data.people.some((person) => person.id === data.me) ? data.me : "";
});

const money = (value: string) => moneyText(value, props.draft.currency);
const now = computed(() => priced(props.draft));
const lines = computed(() => props.draft.ticked.map((key, n) => {
  const [site = "", product = ""] = key.split("|");
  const amount = now.value.amounts[n];
  return { key, site: props.page.sites.find((one) => one.id === site)?.name ?? "",
    product: props.draft.names[product],
    price: amount ? money(amount) : t(now.value.total ? "newContract.check.inTotal" : "newContract.check.notPriced") };
}));
const facts = computed(() => [
  { label: t("newContract.check.total"),
    value: now.value.shown === null ? t("newContract.check.notPriced") : money(amountText(now.value.shown)) },
  { label: t("newContract.check.period"), value: periodText(props.draft.startsOn, props.draft.endsOn) },
  { label: t("newContract.check.billedTo"), value: props.billedName ?? t("newContract.check.none") },
]);
</script>

<template>
  <div class="grid gap-4">
    <template v-if="asking">
      <h3 class="font-semibold text-ink-strong">
        {{ t("newContract.check.who") }}
      </h3>
      <p
        v-if="failed"
        role="alert"
        class="text-sm text-fv-area-danger-ink"
      >
        {{ t("newContract.save.ownersFailed") }}
      </p>
      <div class="grid gap-4 sm:grid-cols-2">
        <div class="min-w-0">
          <label
            :for="`${id}-owner`"
            class="field-label"
          >{{ t("contractPage.owner") }}</label>
          <SelectField
            :id="`${id}-owner`"
            v-model="owner"
            :options="owners"
            :placeholder="t('contractPage.notChosen')"
          />
        </div>
        <div class="min-w-0">
          <label
            :for="`${id}-follow`"
            class="field-label"
          >{{ t("contractPage.followUp") }}</label>
          <input
            :id="`${id}-follow`"
            v-model="followUp"
            type="date"
            class="field"
          >
        </div>
      </div>
    </template>
    <template v-else>
      <p class="font-semibold text-ink-strong wrap-anywhere">
        <bdi>{{ page.name }}</bdi>
      </p>
      <dl class="card flex flex-wrap gap-x-8 gap-y-2 p-3">
        <div
          v-for="fact in facts"
          :key="fact.label"
          class="min-w-0"
        >
          <dt class="text-sm text-ink-muted">
            {{ fact.label }}
          </dt>
          <dd class="font-semibold text-ink-strong wrap-anywhere">
            <bdi>{{ fact.value }}</bdi>
          </dd>
        </div>
      </dl>
      <div
        v-if="own?.length"
        class="text-sm wrap-anywhere"
      >
        <p class="font-semibold">
          {{ t("editDeal.ownStarts") }}
        </p>
        <p
          v-for="each in own"
          :key="each"
        >
          <bdi>{{ each }}</bdi>
        </p>
      </div>
      <p
        v-if="!lines.length"
        class="text-sm text-ink-muted"
      >
        {{ t("newContract.check.noLines") }}
      </p>
      <ul
        v-else
        class="card divide-y divide-fv-line"
        data-testid="check-lines"
      >
        <li
          v-for="line in lines"
          :key="line.key"
          class="flex flex-wrap justify-between gap-x-4 px-3 py-2 text-sm"
        >
          <span class="min-w-0 wrap-anywhere">
            <bdi class="block font-semibold">{{ line.site }}</bdi>
            <bdi>{{ line.product }}</bdi>
          </span>
          <span class="text-ink-muted">{{ line.price }}</span>
        </li>
      </ul>
      <p
        v-if="editing"
        class="rounded-lg bg-brand-wash p-3 text-sm"
      >
        {{ t("editDeal.next") }}
      </p>
      <div
        v-else
        class="rounded-lg bg-brand-wash p-3 text-sm"
      >
        <p class="font-semibold text-ink-strong">
          {{ t("newContract.check.next") }}
        </p>
        <p>{{ t("newContract.check.deal") }}</p>
        <p>{{ t("newContract.check.agreed") }}</p>
        <p v-if="!billedName || !lines.length || !now.shown">
          {{ t("newContract.check.cannotAgree") }}
        </p>
      </div>
    </template>
  </div>
</template>
