<script setup lang="ts">
// Renewals (CON-6): cover that ends within 60 days, or ended and was not renewed, in three tabs.
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import DirectCoverDialog from "@/clients/DirectCoverDialog.vue";
import ClientInitials from "@/clients/ClientInitials.vue";
import type { Said } from "@/clients/form";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { moneyText } from "../contract";
import NotRenewingDialog from "./NotRenewingDialog.vue";
import RenewDialog from "./RenewDialog.vue";
import { endsText, graceText, leftText, open, siteText, TABS, unique, type RenewalList, type RenewalRow, type Tab }
  from "./renewals";

const session = useSession();
const may = (key: string): boolean => session.person?.permissions.has(key) ?? false;
const mayWrite = computed(() => may("contracts.agreement.write"));
const mayManage = computed(() => may("contracts.cover.release") && may("contracts.client.read"));

const tab = ref<Tab>("yearly");
const listed = ref<RenewalList | null>(null);
const shown = ref<Tab | null>(null);
const failed = ref(false);
const said = ref<Said | null>(null);
const unopened = ref(false);
const stop = ref<InstanceType<typeof NotRenewingDialog> | null>(null);
const change = ref<InstanceType<typeof DirectCoverDialog> | null>(null);
const renew = ref<InstanceType<typeof RenewDialog> | null>(null);
const saved = ref<{ id: string; number: string } | null>(null); // the renewal just saved, named above the list
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  const of = tab.value;
  failed.value = false;
  let found: RenewalList | undefined;
  try {
    found = (await api.GET("/api/renewals", { params: { query: { tab: of } } })).data;
  } catch {
    found = undefined;
  }
  if (mine !== asked) return; // an older answer, arriving late
  if (found) {
    listed.value = found;
    shown.value = of;
  } else failed.value = true;
}
onMounted(read);
watch(tab, () => {
  said.value = null;
  saved.value = null;
  unopened.value = false;
  void read();
});
/** The rows on hand are of another tab: not shown while the new ones are read. */
const loading = computed(() => shown.value !== tab.value);
const renewKey = computed(() => (tab.value === "free_year" ? "renewals.renew.make" : "renewals.renew.button"));
const rows = computed(() => listed.value?.rows ?? []);
const more = computed(() => (listed.value?.counts[tab.value] ?? 0) > rows.value.length);

/** Under the client's name. Yearly: the contracts and how many lines; else the site and product. */
function contracts(row: RenewalRow): { id: string; number: string }[] {
  return unique(row.lines.map((line) => line.agreement_id)).flatMap((id) => {
    const line = row.lines.find((one) => one.agreement_id === id)!;
    return id ? [{ id, number: line.agreement_number! }] : [];
  });
}
function linesText(row: RenewalRow): string {
  const sites = unique(row.lines.map((line) => line.site_id)).length;
  if (row.lines.length === 1) return t("contractPage.oneLine");
  const count = String(row.lines.length);
  return sites === 1 ? t("contractPage.lines", { count })
    : t("contractPage.linesAtSites", { count, sites: String(sites) });
}
const where = (row: RenewalRow): string => `${siteText(row.lines[0]!)} · ${row.lines[0]!.product_name}`;

/** The renewals already booked for lines of a row. */
function booked(row: RenewalRow): { id: string; text: string }[] {
  const found = new Map(row.lines.flatMap((line) => (line.renewal ? [[line.renewal.agreement_id, line.renewal]] : [])));
  return [...found.values()].map((one) => ({ id: one.agreement_id,
    text: t(one.status === "proposed" ? "renewals.savedDeal" : "renewals.agreed", { number: one.number }) }));
}

function notRenewing(row: RenewalRow): void {
  stop.value?.open(row.client_name, open(row)); // the window names these lines, and only these
}

function renewed(deal: components["schemas"]["Deal"], client: string, lines: number): void {
  const title = t(deal.status === "proposed" ? "renewals.renew.savedDeal" : "renewals.renew.savedAgreed",
    { number: deal.number });
  said.value = { title, text: lines === 1 ? t("renewals.renew.savedOne", { client })
    : t("renewals.renew.savedMany", { client, n: String(lines) }) };
  saved.value = { id: deal.id, number: deal.number };
  void read();
}

function takenOff(taken: components["schemas"]["TakenOff"]): void {
  saved.value = null;
  said.value = { title: t("renewals.stop.done"), text: taken.by
    ? t("renewals.stop.doneBy", { client: taken.client_name, name: taken.by, reason: taken.reason })
    : t("renewals.stop.doneText", { client: taken.client_name, reason: taken.reason }) };
  void read();
}

/** The window of the client's page: it needs the cover's start and version, which the list does not carry. */
let opening = 0;
async function changeEnd(row: RenewalRow): Promise<void> {
  const line = row.lines[0]!;
  const mine = ++opening;
  unopened.value = false;
  let manage: components["schemas"]["LineManage"][] | null | undefined;
  try {
    manage = (await api.GET("/api/contracts/clients/{client_id}/cover",
      { params: { path: { client_id: row.client_id } } })).data?.manage;
  } catch {
    manage = undefined;
  }
  if (mine !== opening) return;
  for (const found of manage ?? []) {
    const cover = found.direct.find((one) => one.id === line.entitlement_id);
    if (!cover) continue;
    change.value?.open({ mode: "change", kind: cover.kind as "cloud" | "free", cover, today: found.today,
      others: found.direct.filter((one) => one.id !== cover.id), clientName: row.client_name,
      siteName: line.site_name, productName: line.product_name });
    return;
  }
  unopened.value = true;
  void read();
}

function changed(now: Said): void {
  said.value = now;
  saved.value = null;
  void read();
}

const CHIP = "inline-block rounded-full px-2.5 py-0.5 text-sm font-semibold";
const chip = (row: RenewalRow): string => (row.lines[0]!.days_left < 0
  ? "bg-fv-area-danger-bg text-fv-area-danger-ink" : "bg-fv-area-ochre-bg text-fv-area-ochre-ink");
const CELL = "block min-w-0 break-words py-1 md:table-cell md:px-3 md:py-3 md:align-middle md:first:pl-4 md:last:pr-4";
const heads = computed(() => (tab.value === "yearly" ? ["client", "ends", "lastTotal", "renewal"] as const
  : tab.value === "free_year" ? ["clientProduct", "freeEnds"] as const
    : ["clientProduct", "kind", "coverEnds"] as const));
</script>

<template>
  <p class="mb-4 text-ink-muted">
    {{ t("renewals.text") }}
  </p>
  <div
    v-if="listed"
    class="card mb-4 inline-flex max-w-full flex-wrap gap-1 p-1"
    role="group"
    :aria-label="t('renewals.tabsLabel')"
  >
    <button
      v-for="one in TABS"
      :key="one"
      type="button"
      :aria-pressed="tab === one"
      :class="['btn btn-quiet btn-row', tab === one && 'bg-brand-wash text-brand-ink']"
      @click="tab = one"
    >
      {{ t(`renewals.tab.${one}`) }} <span class="text-ink-muted">{{ listed.counts[one] ?? 0 }}</span>
    </button>
  </div>
  <div role="status">
    <div
      v-if="said"
      class="mb-4 rounded-xl bg-fv-area-teal-bg p-4"
      data-testid="renewals-said"
    >
      <p class="font-semibold text-fv-area-teal-ink">
        {{ said.title }}
      </p>
      <p class="text-sm text-text wrap-anywhere">
        {{ said.text }}
      </p>
      <RouterLink
        v-if="saved"
        :to="{ name: 'contracts-contract', params: { id: saved.id } }"
        class="link text-sm"
      >
        {{ t("renewals.renew.open", { number: saved.number }) }}
      </RouterLink>
    </div>
  </div>
  <p
    v-if="unopened"
    role="alert"
    class="mb-4 rounded-lg bg-fv-area-danger-bg p-3 text-sm text-fv-area-danger-ink"
  >
    {{ t("renewals.unopened") }}
  </p>
  <ErrorState
    v-if="failed"
    @retry="read()"
  />
  <LoadingState v-else-if="!listed || loading" />
  <EmptyState
    v-else-if="rows.length === 0"
    :title="t('renewals.empty')"
    :text="t('renewals.emptyText')"
  />
  <div
    v-else
    class="card overflow-hidden"
  >
    <table
      role="table"
      :aria-label="t(`renewals.tab.${tab}`)"
      class="block w-full border-collapse text-left text-text md:table"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="head in heads"
            :key="head"
            role="columnheader"
            scope="col"
            class="table-head first:pl-4"
          >
            {{ t(`renewals.head.${head}`) }}
          </th>
          <th
            role="columnheader"
            scope="col"
            class="table-head"
          >
            <span class="sr-only">{{ t("renewals.head.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="row in rows"
          :key="row.lines[0]!.entitlement_id"
          role="row"
          class="flex flex-col border-b border-fv-line px-4 py-3 last:border-b-0 md:table-row md:p-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold']"
          >
            <span class="flex items-center gap-3">
              <ClientInitials
                :id="row.client_id"
                :name="row.client_name"
              />
              <span class="min-w-0">
                <RouterLink
                  :to="{ name: 'contracts-client', params: { id: row.client_id } }"
                  class="link"
                >
                  <bdi>{{ row.client_name }}</bdi>
                </RouterLink>
                <span class="block text-sm font-normal text-ink-muted">
                  <template v-if="tab === 'yearly'">
                    <template
                      v-for="one in contracts(row)"
                      :key="one.id"
                    >
                      <RouterLink
                        :to="{ name: 'contracts-contract', params: { id: one.id } }"
                        class="link"
                      >{{ one.number }}</RouterLink>{{ " · " }}
                    </template>{{ linesText(row) }}
                  </template>
                  <bdi v-else>{{ where(row) }}</bdi>
                </span>
              </span>
            </span>
          </th>
          <td
            v-if="tab === 'cloud_free'"
            role="cell"
            :class="CELL"
          >
            {{ t(row.lines[0]!.kind === "cloud" ? "renewals.cloud" : "renewals.free") }}
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span :class="[CHIP, chip(row)]">{{ leftText(row.lines) }}</span>
            <span class="block text-sm text-ink-muted">{{ endsText(row.lines) }}</span>
          </td>
          <template v-if="tab === 'yearly'">
            <td
              role="cell"
              :class="CELL"
            >
              <span class="md:hidden">{{ `${t("renewals.head.lastTotal")}: ` }}</span>
              <template v-if="row.total !== null && row.currency">
                <span class="whitespace-nowrap">{{ moneyText(row.total, row.currency) }}</span>
                <span class="text-sm text-ink-muted md:block">{{ t("contractList.beforeTax") }}</span>
              </template>
              <template v-else>
                {{ t("contractList.notPriced") }}
              </template>
            </td>
            <td
              role="cell"
              :class="CELL"
            >
              <RouterLink
                v-for="one in booked(row)"
                :key="one.id"
                :to="{ name: 'contracts-contract', params: { id: one.id } }"
                class="link block"
              >
                {{ one.text }}
              </RouterLink>
              <span
                v-if="open(row).length"
                class="block text-ink-label"
              >{{ booked(row).length
                ? t("renewals.restNotStarted", { n: String(open(row).length) }) : t("renewals.notStarted") }}</span>
              <span class="block text-sm text-ink-muted">{{ graceText(row) }}</span>
            </td>
          </template>
          <td
            role="cell"
            :class="[CELL, 'max-md:pt-2 md:text-right']"
          >
            <!-- Outside the yearly tab a booked renewal has no column of its own. -->
            <template v-if="tab !== 'yearly'">
              <RouterLink
                v-for="one in booked(row)"
                :key="one.id"
                :to="{ name: 'contracts-contract', params: { id: one.id } }"
                class="link block"
              >
                {{ one.text }}
              </RouterLink>
              <span
                v-if="graceText(row)"
                class="block text-sm text-ink-muted"
              >{{ graceText(row) }}</span>
            </template>
            <span class="inline-flex flex-wrap items-center gap-2">
              <template v-if="tab === 'cloud_free'">
                <button
                  v-if="mayManage"
                  type="button"
                  class="btn btn-outline btn-row"
                  :aria-label="t('renewals.for', { action: t('renewals.changeEnd'), name: `${row.client_name}, ${row.lines[0]!.product_name}` })"
                  @click="changeEnd(row)"
                >
                  {{ t("renewals.changeEnd") }}
                </button>
                <span
                  v-else
                  class="text-sm text-ink-muted"
                >{{ t("renewals.managerDecides") }}</span>
              </template>
              <button
                v-if="mayWrite && open(row).length"
                type="button"
                class="btn btn-outline btn-row"
                :aria-label="t('renewals.for', { action: t('renewals.stop.button'), name: tab === 'yearly'
                  ? row.client_name : `${row.client_name}, ${row.lines[0]!.product_name}` })"
                @click="notRenewing(row)"
              >
                {{ t("renewals.stop.button") }}
              </button>
              <button
                v-if="mayWrite && tab !== 'cloud_free' && open(row).length"
                type="button"
                class="btn btn-fill btn-row"
                :aria-label="t('renewals.for', { action: t(renewKey), name: tab === 'yearly'
                  ? row.client_name : `${row.client_name}, ${row.lines[0]!.product_name}` })"
                @click="renew?.open(row, tab === 'free_year')"
              >
                {{ t(renewKey) }}
              </button>
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p
    v-if="listed && !loading && !failed && more"
    class="mt-3 text-sm text-ink-muted"
  >
    {{ t("renewals.first", { shown: String(rows.length), count: String(listed.counts[tab]) }) }}
  </p>
  <RenewDialog
    v-if="mayWrite"
    ref="renew"
    @saved="renewed"
    @stale="read()"
  />
  <NotRenewingDialog
    ref="stop"
    @saved="takenOff"
    @stale="read()"
  />
  <DirectCoverDialog
    v-if="mayManage"
    ref="change"
    @saved="changed"
    @stale="read()"
  />
</template>
