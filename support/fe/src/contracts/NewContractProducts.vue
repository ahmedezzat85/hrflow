<script setup lang="ts">
// Step 2 of the new contract (CON-1d): each tick is one line of cover. What the client already uses comes first; a
// product covered on these dates cannot be ticked. A product the client does not have is added to them when the
// contract is saved, which needs the right to change clients.
import { computed, onBeforeUnmount, onMounted, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { ClientPage } from "@/clients/client";
import DistributorPicker from "@/clients/DistributorPicker.vue";
import { boughtText } from "@/clients/products";
import SiteForm from "@/clients/SiteForm.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { dateText } from "./contract";
import { coveredText, lineKey, type Bought, type Clash, type Draft } from "./newContract";

type Product = components["schemas"]["Product"];
interface Row { key: string; name: string; note: string; covered: Clash[]; added: boolean }

const draft = defineModel<Draft>("draft", { required: true });
const page = defineModel<ClientPage | null>("page", { required: true });

const id = useId();
const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const products = ref<Product[]>([]); // HRFlow's supported, active products
const covered = ref<Clash[]>([]);
const failed = ref(false);
const loading = ref(true);
const more = ref<string[]>([]); // sites showing the products the client does not use there
const siteForm = ref<InstanceType<typeof SiteForm> | null>(null);
const picker = ref<InstanceType<typeof DistributorPicker> | null>(null);
let gone = false;
onBeforeUnmount(() => (gone = true));

async function load(): Promise<void> {
  const client_id = draft.value.client!.id;
  loading.value = true;
  failed.value = false;
  try {
    const [client, offered, taken] = await Promise.all([
      api.GET("/api/clients/{client_id}", { params: { path: { client_id } } }),
      api.GET("/api/products"),
      api.GET("/api/agreements/cover",
        { params: { query: { client_id, start_date: draft.value.startsOn, end_date: draft.value.endsOn } } }),
    ]);
    if (gone) return;
    if (!client.data || !offered.data || !taken.data) failed.value = true;
    else {
      products.value = offered.data.products.filter((product) => product.is_supported);
      covered.value = taken.data.covered;
      // What was ticked and is covered by now is no longer part of the contract.
      const blocked = new Set(taken.data.covered.map((one) => lineKey(one.site_id, one.product_id)));
      draft.value.ticked = draft.value.ticked.filter((key) => !blocked.has(key));
      page.value = client.data;
    }
  } catch {
    failed.value = true;
  }
  loading.value = false;
}
onMounted(load);

const empty = computed(() => page.value?.products.length === 0); // nothing yet: every product is offered
const nameOf = (product: Product) => product.name.trim() || product.code;

function rows(siteId: string): Row[] {
  const client = page.value!;
  const used = client.products.filter((line) => line.site_id === siteId);
  const found: Row[] = used.map((line) => {
    const key = lineKey(siteId, line.product_id);
    return { key, name: line.product_name, added: false,
      note: line.distributor ? t("newContract.through", { name: line.distributor.name }) : boughtText(line.bought),
      covered: covered.value.filter((one) => lineKey(one.site_id, one.product_id) === key) };
  });
  for (const product of mayChange.value ? products.value : []) {
    const key = lineKey(siteId, product.id);
    const shown = empty.value || more.value.includes(siteId) || draft.value.ticked.includes(key);
    if (shown && !used.some((line) => line.product_id === product.id)) {
      found.push({ key, name: nameOf(product), note: empty.value ? "" : t("newContract.newHere"), covered: [], added: true });
    }
  }
  return found;
}
const sites = computed(() => (page.value?.sites ?? []).map((site) => ({
  ...site, rows: rows(site.id), used: page.value!.products.some((line) => line.site_id === site.id),
  others: mayChange.value && !empty.value && !more.value.includes(site.id)
    && products.value.some((product) => !rows(site.id).some((row) => row.key === lineKey(site.id, product.id))),
})));

function tick(key: string, on: boolean): void {
  draft.value.ticked = on ? [...draft.value.ticked, key] : draft.value.ticked.filter((one) => one !== key);
}

const anyNew = computed(() => empty.value || sites.value.some((site) => site.rows.some((row) => row.added)));
const boughtOptions = (["direct", "distributor", "not_set"] as const).map((value) => ({ value, label: boughtText(value) }));
const count = computed(() => draft.value.ticked.length);
</script>

<template>
  <div>
    <h3 class="font-semibold text-ink-strong">
      {{ t("newContract.what") }}
    </h3>
    <LoadingState v-if="loading" />
    <ErrorState
      v-else-if="failed"
      @retry="load"
    />
    <p
      v-else-if="page?.archived_at"
      role="alert"
      class="mt-2 text-sm text-text"
    >
      {{ t("clientSearch.isArchived", { name: page.name }) }}
    </p>
    <template v-else>
      <p class="mb-3 text-sm text-ink-muted">
        {{ empty
          ? t(mayChange ? "newContract.noProducts" : "newContract.noProductsReadOnly")
          : t("newContract.checked", { start: dateText(draft.startsOn, "long"), end: dateText(draft.endsOn, "long") }) }}
      </p>
      <fieldset
        v-for="site in sites"
        :key="site.id"
        class="mb-4"
        data-testid="contract-site"
      >
        <legend class="mb-2 text-sm font-semibold text-ink-strong">
          <bdi>{{ site.name }}</bdi>
          <span
            v-if="site.used"
            class="ml-2 font-normal text-ink-muted"
          >{{ t("newContract.usedHere") }}</span>
        </legend>
        <label
          v-for="row in site.rows"
          :key="row.key"
          :class="['mb-1.5 flex items-start gap-3 rounded-lg border p-3',
                   draft.ticked.includes(row.key) ? 'border-accent bg-brand-wash' : 'border-fv-line',
                   row.covered.length ? 'text-ink-muted' : 'cursor-pointer']"
        >
          <input
            type="checkbox"
            class="mt-0.5 size-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            :checked="draft.ticked.includes(row.key)"
            :disabled="row.covered.length > 0"
            @change="tick(row.key, ($event.target as HTMLInputElement).checked)"
          >
          <span class="min-w-0">
            <bdi class="block break-words font-semibold">{{ row.name }}</bdi>
            <span
              v-if="row.note"
              class="block break-words text-sm text-ink-muted"
            >{{ row.note }}</span>
            <span
              v-for="(clash, n) in row.covered"
              :key="n"
              class="block text-sm font-semibold"
            >{{ coveredText(clash) }}</span>
          </span>
        </label>
        <button
          v-if="site.others"
          type="button"
          class="btn btn-outline"
          @click="more = [...more, site.id]"
        >
          <AppIcon name="plus" />{{ t("newContract.addProduct", { site: site.name }) }}
        </button>
      </fieldset>
      <button
        v-if="mayChange"
        type="button"
        class="btn btn-outline"
        @click="siteForm?.open()"
      >
        <AppIcon name="plus" />{{ t("newContract.addSite") }}
      </button>

      <div
        v-if="anyNew && mayChange"
        class="mt-4"
      >
        <label
          :for="`${id}-bought`"
          class="field-label"
        >{{ t("client.boughtThrough") }}</label>
        <SelectField
          :id="`${id}-bought`"
          :model-value="draft.bought"
          :options="boughtOptions"
          @update:model-value="draft.bought = $event as Bought"
        />
        <p
          v-if="draft.bought === 'distributor'"
          class="mt-2 text-sm text-text"
        >
          <bdi v-if="draft.distributor">{{ draft.distributor.name }}</bdi>
          <button
            type="button"
            class="link ml-2"
            @click="picker?.open()"
          >
            {{ t(draft.distributor ? "newContract.changeDistributor" : "newContract.chooseDistributor") }}
          </button>
        </p>
        <p class="mt-1 text-sm text-ink-muted">
          {{ t("newContract.boughtFor") }}
        </p>
      </div>

      <p
        role="status"
        class="mt-4 text-sm text-ink-muted"
      >
        {{ t(count === 1 ? "newContract.oneTicked" : "newContract.ticked", { count: String(count) }) }}
        <template v-if="count === 0">
          {{ t("newContract.withoutProducts") }}
        </template>
      </p>
      <SiteForm
        ref="siteForm"
        :client="page!"
        @changed="page = $event"
      />
      <DistributorPicker
        ref="picker"
        :client="page!.id"
        :text="page!.name"
        @choose="draft.distributor = { id: $event.id, name: $event.name }"
      />
    </template>
  </div>
</template>
