<script setup lang="ts">
// Adding a site or product to an active contract during the year (CON-4). The server works out each line's first day
// and suggested price and has the last word on every rule. The window sends the version it opened on; if the contract
// changes, it stops. The added lines wait for their own release, which the page then offers.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { ClientPage } from "@/clients/client";
import DistributorPicker from "@/clients/DistributorPicker.vue";
import { boughtText } from "@/clients/products";
import { zoneOptions, type TimeZone } from "@/clients/zones";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, type ContractPage } from "./contract";
import { sent } from "./dealSteps";
import { amountText, cents, coveredText, type Bought, type Clash } from "./newContract";

type Product = components["schemas"]["Product"];
type Suggestion = components["schemas"]["LineSuggestion"];

const props = defineProps<{ contract: ContractPage; refresh: () => Promise<ContractPage | null> }>();
const emit = defineEmits<{ unread: [] }>();

const NEW = ""; // the site choice "a new site"
const REFUSED: Record<string, () => string> = {
  "wrong status": () => t("dealStep.statusChanged"),
  "contract was ended": () => t("addLines.refused.ended"),
  "date after the contract ends": () => t("addLines.refused.after"),
  "date before the start": () => t("addLines.refused.before"),
  "product twice": () => t("dealStep.agree.productTwice"),
  "amounts do not fit": () => t("addLines.refused.amounts"),
};

const id = useId();
const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const picker = ref<InstanceType<typeof DistributorPicker> | null>(null);
const client = ref<ClientPage | null>(null);
const products = ref<Product[]>([]);
const zones = ref<TimeZone[]>([]);
const covered = ref<Clash[] | null>(null); // null: not known for the chosen end date
const version = ref(0); // the contract's, as opened
const siteId = ref(NEW);
const siteName = ref("");
const zone = ref("Africa/Cairo");
const ends = ref("");
const ticked = ref<string[]>([]); // product ids
const prices = ref<Record<string, string>>({});
const typed = ref(new Set<string>()); // prices a person changed: a new suggestion leaves them
const suggested = ref<Record<string, Suggestion>>({});
const bought = ref<Bought>("direct");
const distributor = ref<{ id: string; name: string } | null>(null);
const busy = ref(false);
const problem = ref("");
const changedByOther = ref(false);
// Made once for each window, so that a second press finds the lines saved.
let ids: Record<string, string> = {};
let newSiteId = "";
let opening = 0;
let asking = 0;

const stopped = computed(() => changedByOther.value
  || (!!client.value && (props.contract.version !== version.value || props.contract.status !== "active")));
const newSite = computed(() => siteId.value === NEW);
const sites = computed(() => (client.value?.sites ?? []));
const siteOptions = computed(() => [...sites.value.map((site) => ({ value: site.id, label: site.name })),
  ...(mayChange.value ? [{ value: NEW, label: t("addLines.newSite") }] : [])]);
const zonesShown = computed(() => zoneOptions(zones.value, [zone.value, ...sites.value.map((site) => site.time_zone)]));

const has = (productId: string) => !newSite.value
  && !!client.value?.products.some((line) => line.site_id === siteId.value && line.product_id === productId);
/** What can be chosen at the site: what the client uses there, and for those who may add, every supported product. */
const rows = computed(() => {
  const used = newSite.value ? [] : (client.value?.products ?? []).filter((line) => line.site_id === siteId.value);
  const all = used.map((line) => ({ product: line.product_id, name: line.product_name }));
  for (const one of mayChange.value ? products.value : []) {
    if (!has(one.id)) all.push({ product: one.id, name: one.name.trim() || one.code });
  }
  return all.map((row) => ({ ...row, covered: newSite.value ? [] : (covered.value ?? []).filter((clash) =>
    clash.site_id === siteId.value && clash.product_id === row.product) }));
});
// Every ticked line: one found to be covered stays, and stops the save until the person unticks it or changes the date.
const chosen = computed(() => rows.value.filter((row) => ticked.value.includes(row.product)));
const clashing = computed(() => chosen.value.some((row) => row.covered.length > 0));
const anyNew = computed(() => chosen.value.some((row) => !has(row.product)));
const boughtOptions = (["direct", "distributor", "not_set"] as const).map((value) => ({ value, label: boughtText(value) }));

/** Today where the site is: the day a new line starts there, as the server judges it. */
const todayAt = (timeZone: string) => new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date());

const coverFailed = ref(false);
let checking = 0; // only the latest answer counts

/** What already covers the site's products from the day a new line would start there to the chosen end. */
async function readCover(): Promise<void> {
  const mine = ++checking;
  covered.value = null;
  coverFailed.value = false;
  if (!client.value || !ends.value) return;
  if (newSite.value) {
    covered.value = [];
    return;
  }
  const site = sites.value.find((one) => one.id === siteId.value)!;
  const start = [todayAt(site.time_zone), props.contract.start_date ?? ""].sort().at(-1)!;
  if (ends.value < start) return;
  const { data } = await api.GET("/api/agreements/cover",
    { params: { query: { client_id: props.contract.client_id, start_date: start, end_date: ends.value } } })
    .catch(() => ({ data: undefined }));
  if (mine !== checking) return;
  if (data) covered.value = data.covered;
  else coverFailed.value = true;
}

/** Asks the server for the first day and the price of each ticked line, as the site and end date are now. */
async function suggest(): Promise<void> {
  const mine = ++asking;
  suggested.value = {};
  const where = newSite.value ? { time_zone: zone.value } : { site_id: siteId.value };
  const end = ends.value;
  if (!end) return;
  await Promise.all(ticked.value.map(async (product) => {
    const { data, error } = await api.GET("/api/agreements/{agreement_id}/lines/suggestion", { params: {
      path: { agreement_id: props.contract.id }, query: { product_id: product, end_date: end, ...where } } })
      .catch(() => ({ data: undefined, error: undefined }));
    if (mine !== asking) return;
    if (!data) {
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      problem.value = (typeof detail === "string" && REFUSED[detail]?.()) || t("addLines.noPrice");
      return;
    }
    suggested.value[product] = data;
    if (!typed.value.has(product)) prices.value[product] = data.amount === null ? "" : String(data.amount);
  }));
}
watch([siteId, zone, ends], () => { problem.value = ""; void suggest(); void readCover(); });

function choose(site: string): void {
  siteId.value = site;
  ticked.value = [];
  typed.value = new Set();
  prices.value = {};
}

function tick(product: string, on: boolean): void {
  problem.value = "";
  ticked.value = on ? [...ticked.value, product] : ticked.value.filter((one) => one !== product);
  if (on) ids[`${siteId.value}|${product}`] ??= crypto.randomUUID();
  void suggest();
}

async function open(): Promise<void> {
  const mine = ++opening;
  asking += 1;
  version.value = props.contract.version;
  client.value = null;
  covered.value = null;
  checking += 1;
  coverFailed.value = false;
  ticked.value = [];
  typed.value = new Set();
  prices.value = {};
  suggested.value = {};
  ids = {};
  newSiteId = crypto.randomUUID();
  siteName.value = problem.value = "";
  zone.value = "Africa/Cairo";
  ends.value = "";
  bought.value = "direct";
  distributor.value = null;
  changedByOther.value = busy.value = false;
  await dialog.value?.open();
  const [found, offered, places] = await Promise.all([
    api.GET("/api/clients/{client_id}", { params: { path: { client_id: props.contract.client_id } } }),
    api.GET("/api/products"),
    api.GET("/api/time-zones"),
  ]).catch(() => [{ data: undefined }, { data: undefined }, { data: undefined }] as const);
  if (mine !== opening) return;
  if (!found.data || !offered.data) {
    problem.value = t("addLines.unread");
    return;
  }
  client.value = found.data;
  products.value = offered.data.products.filter((product) => product.is_supported);
  zones.value = places.data ?? [];
  siteId.value = found.data.sites[0]?.id ?? NEW;
  ends.value = props.contract.end_date ?? "";
}

const money = (value: string) => {
  const found = cents(value);
  return found === null ? null : amountText(found);
};
const ready = computed(() => !!client.value && covered.value !== null && !clashing.value && chosen.value.length > 0
  && chosen.value.every((row) => suggested.value[row.product] && money(prices.value[row.product] ?? "") !== null));

function clashText(clashes: Clash[]): string {
  const names = clashes.map((clash) => [rows.value.find((row) => row.product === clash.product_id)?.name,
    clash.number].filter(Boolean).join(", "));
  return t("dealStep.agree.covered", { what: [...new Set(names)].join("; ") });
}

async function submit(): Promise<void> {
  if (busy.value || stopped.value || session.savesBlocked || !ready.value) return;
  problem.value = "";
  const name = siteName.value.trim();
  if (newSite.value && !name) problem.value = t("addLines.siteNeeded");
  else if (newSite.value && sites.value.some((site) => site.name.trim().toLowerCase() === name.toLowerCase())) {
    problem.value = t("addLines.siteTaken");
  } else if (anyNew.value && bought.value === "distributor" && !distributor.value) {
    problem.value = t("addLines.distributorNeeded");
  }
  if (problem.value) return;
  const mine = opening;
  const site = newSite.value ? newSiteId : siteId.value;
  const lines = chosen.value.map((row) => ({
    id: ids[`${siteId.value}|${row.product}`]!, site_id: site, product_id: row.product,
    amount: money(prices.value[row.product]!)!, starts_on: suggested.value[row.product]!.starts_on,
    end_date: ends.value === props.contract.end_date ? null : ends.value,
    bought: has(row.product) ? "not_set" as const : bought.value,
    distributor_id: !has(row.product) && bought.value === "distributor" ? distributor.value!.id : null,
  }));
  busy.value = true;
  const request = api.POST("/api/agreements/{agreement_id}/lines", { params: { path: { agreement_id: props.contract.id } },
    body: { version: version.value, lines,
      new_site: newSite.value ? { id: newSiteId, name, time_zone: zone.value } : null } });
  const answered = await request.catch(() => null);
  const answer = await sent(request);
  const dayChanged = answered?.response.status === 409
    && (answered.error as { detail?: unknown } | undefined)?.detail === "the day changed";
  // Whatever the answer, the page is read again: the save may be stored all the same.
  const now = await props.refresh();
  if (mine !== opening) return;
  busy.value = false; // a locked window would open again
  if ("ok" in answer) {
    dialog.value?.close();
    if (!now) emit("unread");
  } else if (dayChanged) {
    await suggest();
    problem.value = t("addLines.dayChanged");
  } else if ("other" in answer) changedByOther.value = true;
  else if ("problem" in answer) problem.value = answer.problem;
  else if (answer.refused.detail === "already covered") {
    problem.value = clashText(answer.refused.clashes ?? []);
    await readCover();
  } else problem.value = REFUSED[answer.refused.detail]?.() ?? t("dealStep.failed");
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('addLines.title')"
    :text="`${contract.number} · ${contract.client_name}`"
    :locked="busy"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      class="grid gap-4"
      data-testid="add-lines-form"
      novalidate
      @submit.prevent="submit()"
    >
      <NotSaved
        v-if="stopped && !busy"
        :title="t(changedByOther ? 'conflict.title' : 'dealStep.notSaved')"
        :text="t('dealStep.lookAgain')"
      />
      <NotSaved
        v-if="problem"
        :title="t('dealStep.notSaved')"
        :text="problem"
      />
      <p
        v-if="!client && !problem"
        class="text-ink-muted"
      >
        {{ t("addLines.reading") }}
      </p>
      <fieldset
        v-if="client"
        :disabled="busy"
        class="grid min-w-0 gap-4"
      >
        <div>
          <label
            :for="`${id}-site`"
            class="field-label"
          >{{ t("addLines.site") }}</label>
          <SelectField
            :id="`${id}-site`"
            :model-value="siteId"
            :options="siteOptions"
            @update:model-value="choose($event)"
          />
        </div>
        <div
          v-if="newSite"
          class="grid gap-4 sm:grid-cols-2"
        >
          <div>
            <label
              :for="`${id}-name`"
              class="field-label"
            >{{ t("addLines.siteName") }}
              <span class="field-note">{{ t("client.required") }}</span></label>
            <input
              :id="`${id}-name`"
              v-model="siteName"
              class="field w-full"
              maxlength="255"
              required
              dir="auto"
            >
          </div>
          <div>
            <label
              :for="`${id}-zone`"
              class="field-label"
            >{{ t("client.timeZone") }}</label>
            <SelectField
              :id="`${id}-zone`"
              v-model="zone"
              :options="zonesShown"
            />
          </div>
        </div>
        <ul
          class="grid gap-1.5"
          :aria-label="t('addLines.products')"
        >
          <li
            v-for="row in rows"
            :key="row.product"
          >
            <label
              :class="['flex items-start gap-3 rounded-lg border p-3 wrap-anywhere',
                       ticked.includes(row.product) ? 'border-accent bg-accent-soft' : 'border-fv-line',
                       row.covered.length ? 'text-ink-muted' : 'cursor-pointer']"
            >
              <input
                type="checkbox"
                class="mt-1"
                :checked="ticked.includes(row.product)"
                :disabled="row.covered.length > 0 && !ticked.includes(row.product)"
                @change="tick(row.product, ($event.target as HTMLInputElement).checked)"
              >
              <span class="min-w-0">
                <bdi class="block font-semibold">{{ row.name }}</bdi>
                <span
                  v-for="(clash, n) in row.covered"
                  :key="n"
                  class="block text-sm"
                >{{ coveredText(clash) }}</span>
              </span>
            </label>
          </li>
        </ul>
        <p
          v-if="clashing"
          role="alert"
          class="text-sm text-danger"
        >
          {{ t("addLines.clashing") }}
        </p>
        <p
          v-if="coverFailed"
          role="alert"
          class="text-sm text-danger"
        >
          {{ t("addLines.coverFailed") }}
          <button
            type="button"
            class="link ml-2"
            @click="readCover()"
          >
            {{ t("states.retry") }}
          </button>
        </p>
        <div
          v-for="row in chosen"
          :key="row.product"
        >
          <label
            :for="`${id}-price-${row.product}`"
            class="field-label wrap-anywhere"
          >{{ t("addLines.price", { product: row.name, currency: contract.currency ?? "" }) }}
            <span class="field-note">{{ t("client.required") }}</span></label>
          <input
            :id="`${id}-price-${row.product}`"
            v-model="prices[row.product]"
            class="field max-w-64"
            inputmode="decimal"
            required
            :aria-invalid="!!prices[row.product] && money(prices[row.product]!) === null"
            @input="typed.add(row.product)"
          >
          <p
            v-if="suggested[row.product]"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ suggested[row.product]!.amount === null
              ? t("addLines.noSuggestion", { days: String(suggested[row.product]!.days) })
              : t("addLines.suggested", { currency: suggested[row.product]!.currency,
                                          amount: String(suggested[row.product]!.amount), days: String(suggested[row.product]!.days) }) }}
          </p>
        </div>
        <div>
          <label
            :for="`${id}-ends`"
            class="field-label"
          >{{ t("addLines.ends") }}</label>
          <input
            :id="`${id}-ends`"
            v-model="ends"
            type="date"
            class="field max-w-64"
            :max="contract.end_date ?? undefined"
          >
          <p class="mt-1 text-sm text-ink-muted">
            {{ t("addLines.endsHint", { date: contract.end_date ? dateText(contract.end_date, "long") : "" }) }}
          </p>
        </div>
        <div v-if="anyNew">
          <label
            :for="`${id}-bought`"
            class="field-label"
          >{{ t("client.boughtThrough") }}</label>
          <SelectField
            :id="`${id}-bought`"
            v-model="bought"
            :options="boughtOptions"
          />
          <p
            v-if="bought === 'distributor'"
            class="mt-2 text-sm wrap-anywhere"
          >
            <bdi v-if="distributor">{{ distributor.name }}</bdi>
            <button
              type="button"
              class="link ml-2"
              @click="picker?.open()"
            >
              {{ t(distributor ? "newContract.changeDistributor" : "newContract.chooseDistributor") }}
            </button>
          </p>
        </div>
        <div class="rounded-lg bg-brand-wash p-3 text-sm">
          <p class="font-semibold text-ink-strong">
            {{ t("dealStep.next") }}
          </p>
          <p>{{ t("addLines.next") }}</p>
          <p>{{ t("addLines.old") }}</p>
        </div>
      </fieldset>
    </form>
    <DistributorPicker
      v-if="client"
      ref="picker"
      :client="client.id"
      :text="client.name"
      @choose="distributor = { id: $event.id, name: $event.name }"
    />
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t("client.cancel") }}
      </button>
      <SaveButton
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || stopped || !ready"
      >
        {{ t("addLines.send") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
