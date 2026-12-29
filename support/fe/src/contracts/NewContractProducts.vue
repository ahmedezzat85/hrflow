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
import { coveredText, lineKey, purchase, withKept, type Bought, type Clash, type Draft, type Kept } from "./newContract";

type Product = components["schemas"]["Product"];
interface Row { key: string; name: string; note: string; covered: Clash[]; added: boolean }

// `kept`: the lines a deal already has. They stay ticked whatever covers them: a renewal's lines are covered until it
// starts. The server has the last word when the deal is agreed.
const props = defineProps<{ kept?: Kept[] }>();
const draft = defineModel<Draft>("draft", { required: true });
const keptKeys = computed(() => (props.kept ?? []).map((line) => lineKey(line.site_id, line.product_id)));
const page = defineModel<ClientPage | null>("page", { required: true });

const id = useId();
const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const products = ref<Product[]>([]); // HRFlow's supported, active products
const covered = ref<Clash[]>([]);
const shown = ref<ClientPage | null>(null); // stays on screen while it is read again; `page` does not
const failed = ref(false);
const dropped = ref(false); // a tick was taken away: it is covered by now, or can no longer be chosen
const more = ref<string[]>([]); // sites showing the products the client does not use there
const siteForm = ref<InstanceType<typeof SiteForm> | null>(null);
const picker = ref<InstanceType<typeof DistributorPicker> | null>(null);
let gone = false;
let turn = 0; // only the latest read counts
onBeforeUnmount(() => (gone = true));

/** Reads the client, the products and the cover again. Until that has worked there is no `page`, so nothing can be
 *  handed on from an older reading. True: the client is active and every tick still stands. */
async function load(): Promise<boolean> {
  const mine = ++turn;
  let stands = false;
  page.value = null;
  const client_id = draft.value.client!.id;
  failed.value = false;
  try {
    const [client, offered, taken] = await Promise.all([
      api.GET("/api/clients/{client_id}", { params: { path: { client_id } } }),
      api.GET("/api/products"),
      api.GET("/api/agreements/cover",
        { params: { query: { client_id, start_date: draft.value.startsOn, end_date: draft.value.endsOn } } }),
    ]);
    if (gone || mine !== turn) return false;
    if (!client.data || !offered.data || !taken.data) {
      failed.value = true;
      shown.value = null;
    }
    else {
      const found = withKept(client.data, props.kept);
      products.value = offered.data.products.filter((product) => product.is_supported);
      covered.value = taken.data.covered;
      // A tick stays only for a line that can still be chosen and is still what was ticked: not covered, at a site
      // that is there, and the same purchase of the client's (or still a product to be added). Otherwise it is taken
      // away, and staff tick again what they see now. A line the deal already has is only ever unticked by the person:
      // saving the deal keeps its product line at the client, whatever is read about it now.
      const blocked = new Set(taken.data.covered.map((one) => lineKey(one.site_id, one.product_id)));
      const open = new Set(found.products.map((line) => lineKey(line.site_id, line.product_id)));
      for (const site of mayChange.value ? client.data.sites : []) {
        for (const product of products.value) open.add(lineKey(site.id, product.id));
      }
      const there = new Set(found.sites.map((site) => site.id));
      const kept = draft.value.ticked.filter((key) => keptKeys.value.includes(key) || (open.has(key) && !blocked.has(key)
        && there.has(key.split("|")[0]!) && draft.value.seen[key] === purchase(found, key)));
      dropped.value = kept.length < draft.value.ticked.length;
      draft.value.ticked = kept;
      page.value = shown.value = found;
      stands = !dropped.value && !found.archived_at;
    }
  } catch {
    if (mine !== turn) return false;
    failed.value = true;
    shown.value = null;
  }
  return stands;
}
onMounted(load);
defineExpose({ load });

// One answer about cover for every row, whether the client has the product yet or not.
const coverOf = (key: string) => covered.value.filter((one) => lineKey(one.site_id, one.product_id) === key);

const empty = computed(() => shown.value?.products.length === 0); // nothing yet: every product is offered
const nameOf = (product: Product) => product.name.trim() || product.code;

function rows(siteId: string): Row[] {
  const client = shown.value!;
  const used = client.products.filter((line) => line.site_id === siteId);
  const found: Row[] = used.map((line) => {
    const key = lineKey(siteId, line.product_id);
    return { key, name: line.product_name, added: false,
      note: !line.id ? t("editDeal.onDeal") : line.distributor ? t("newContract.through", { name: line.distributor.name }) : boughtText(line.bought),
      covered: coverOf(key) };
  });
  for (const product of mayChange.value ? products.value : []) {
    const key = lineKey(siteId, product.id);
    const listed = empty.value || more.value.includes(siteId) || draft.value.ticked.includes(key);
    if (listed && !used.some((line) => line.product_id === product.id)) {
      found.push({ key, name: nameOf(product), note: empty.value ? "" : t("newContract.newHere"),
        covered: coverOf(key), added: true });
    }
  }
  return found;
}
const sites = computed(() => (shown.value?.sites ?? []).map((site) => ({
  ...site, rows: rows(site.id), used: shown.value!.products.some((line) => line.site_id === site.id),
  others: site.version !== undefined && mayChange.value && !empty.value && !more.value.includes(site.id)
    && products.value.some((product) => !rows(site.id).some((row) => row.key === lineKey(site.id, product.id))),
})));

function tick(key: string, name: string, on: boolean): void {
  dropped.value = false;
  if (on) {
    draft.value.seen[key] = purchase(shown.value!, key);
    draft.value.names[key.split("|")[1]!] = name;
  }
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
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <LoadingState v-else-if="!shown" />
    <p
      v-else-if="shown.archived_at"
      role="alert"
      class="mt-2 text-sm text-text"
    >
      {{ t("clientSearch.isArchived", { name: shown.name }) }}
    </p>
    <template v-else>
      <p
        v-if="dropped"
        role="alert"
        class="my-2 text-sm text-fv-area-danger-ink"
      >
        {{ t("newContract.dropped") }}
      </p>
      <p class="mb-3 text-sm text-ink-muted">
        {{ empty
          ? t(mayChange ? "newContract.noProducts" : "newContract.noProductsReadOnly")
          : t("newContract.checked", { start: dateText(draft.startsOn, "long"), end: dateText(draft.endsOn, "long") }) }}
      </p>
      <fieldset
        v-for="site in sites"
        :key="site.id"
        class="mb-4 min-w-0"
        data-testid="contract-site"
      >
        <legend class="mb-2 max-w-full text-sm font-semibold text-ink-strong wrap-anywhere">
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
                   row.covered.length && !keptKeys.includes(row.key) ? 'text-ink-muted' : 'cursor-pointer']"
        >
          <input
            type="checkbox"
            class="mt-0.5 size-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            :checked="draft.ticked.includes(row.key)"
            :disabled="row.covered.length > 0 && !keptKeys.includes(row.key)"
            @change="tick(row.key, row.name, ($event.target as HTMLInputElement).checked)"
          >
          <span class="min-w-0 wrap-anywhere">
            <bdi class="block font-semibold">{{ row.name }}</bdi>
            <span
              v-if="row.note"
              class="block text-sm text-ink-muted"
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
          class="btn btn-outline max-w-full wrap-anywhere"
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
          class="mt-2 text-sm text-text wrap-anywhere"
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
        :client="shown!"
        @changed="load"
      />
      <DistributorPicker
        ref="picker"
        :client="shown!.id"
        :text="shown!.name"
        @choose="draft.distributor = { id: $event.id, name: $event.name }"
      />
    </template>
  </div>
</template>
