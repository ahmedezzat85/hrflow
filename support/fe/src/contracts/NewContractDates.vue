<script setup lang="ts">
// Step 4 of the new contract (CON-1d): the dates, and whether any ticked product is covered on them.
import { onBeforeUnmount, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import type { ClientPage } from "@/clients/client";
import { t } from "@/i18n";
import ErrorState from "@/shared/states/ErrorState.vue";

import { coveredText, lineKey, type Clash, type Draft, type Kept } from "./newContract";

const props = defineProps<{ page: ClientPage; kept?: Kept[] }>(); // `kept`: see NewContractProducts
const draft = defineModel<Draft>("draft", { required: true });
const fit = defineModel<boolean>("fit", { required: true }); // these dates are checked and nothing is in the way

const id = useId();
const clashes = ref<Clash[]>([]);
const standing = ref<Clash[]>([]); // on lines the deal already has: said, but they stop nothing here
const failed = ref(false);
const checking = ref(false);
let turn = 0;
onBeforeUnmount(() => (turn += 1));

async function check(): Promise<void> {
  const mine = ++turn;
  const { startsOn: start_date, endsOn: end_date, client, ticked } = draft.value;
  fit.value = failed.value = false;
  clashes.value = standing.value = [];
  checking.value = false;
  if (!start_date || !end_date || end_date < start_date) return;
  checking.value = true;
  const { data } = await api.GET("/api/agreements/cover",
    { params: { query: { client_id: client!.id, start_date, end_date } } }).catch(() => ({ data: undefined }));
  if (mine !== turn) return;
  checking.value = false;
  if (!data) {
    failed.value = true;
    return;
  }
  const found = data.covered.filter((one) => ticked.includes(lineKey(one.site_id, one.product_id)));
  const kept = (one: Clash) => !!props.kept?.some((line) =>
    line.site_id === one.site_id && line.product_id === one.product_id);
  clashes.value = found.filter((one) => !kept(one));
  standing.value = found.filter(kept);
  fit.value = clashes.value.length === 0;
}
watch(() => [draft.value.startsOn, draft.value.endsOn], check, { immediate: true });

function nameOf(clash: Clash): string {
  const site = props.page.sites.find((one) => one.id === clash.site_id)?.name ?? "";
  const has = props.page.products.find((line) => line.site_id === clash.site_id && line.product_id === clash.product_id);
  return has ? t("newContract.price.lineAt", { product: has.product_name, site }) : site;
}
</script>

<template>
  <div class="grid gap-4">
    <div
      v-if="clashes.length"
      role="alert"
      class="rounded-lg bg-fv-area-danger-bg p-3 text-fv-area-danger-ink wrap-anywhere"
    >
      <p class="font-semibold">
        {{ t("newContract.dates.covered") }}
      </p>
      <p
        v-for="(clash, n) in clashes"
        :key="n"
        class="text-sm"
      >
        <bdi>{{ nameOf(clash) }}</bdi>. {{ coveredText(clash) }}
      </p>
      <p class="text-sm">
        {{ t("newContract.dates.change") }}
      </p>
    </div>
    <div
      v-if="standing.length"
      class="rounded-lg bg-fv-area-ochre-bg p-3 text-fv-area-ochre-ink wrap-anywhere"
    >
      <p class="font-semibold">
        {{ t("editDeal.standing") }}
      </p>
      <p
        v-for="(clash, n) in standing"
        :key="n"
        class="text-sm"
      >
        <bdi>{{ nameOf(clash) }}</bdi>. {{ coveredText(clash) }}
      </p>
    </div>
    <h3 class="font-semibold text-ink-strong">
      {{ t("newContract.dates.title") }}
    </h3>
    <div class="grid gap-4 sm:grid-cols-2">
      <div class="min-w-0">
        <label
          :for="`${id}-start`"
          class="field-label"
        >{{ t("newContract.dates.starts") }}</label>
        <input
          :id="`${id}-start`"
          v-model="draft.startsOn"
          type="date"
          class="field"
        >
      </div>
      <div class="min-w-0">
        <label
          :for="`${id}-end`"
          class="field-label"
        >{{ t("newContract.dates.ends") }}</label>
        <input
          :id="`${id}-end`"
          v-model="draft.endsOn"
          type="date"
          class="field"
        >
        <p class="mt-1 text-sm text-ink-muted">
          {{ t("newContract.dates.hint") }}
        </p>
      </div>
    </div>
    <p
      v-if="draft.startsOn && draft.endsOn && draft.endsOn < draft.startsOn"
      role="alert"
      class="text-sm text-fv-area-danger-ink"
    >
      {{ t("newContract.dates.order") }}
    </p>
    <p
      v-if="checking"
      role="status"
      class="text-sm text-ink-muted"
    >
      {{ t("newContract.dates.checking") }}
    </p>
    <ErrorState
      v-if="failed"
      @retry="check"
    />
  </div>
</template>
