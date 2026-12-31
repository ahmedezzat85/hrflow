<script setup lang="ts">
// Manager decisions (CON-5a): one month's early releases, grace and free cover, with who decided and why. Read only;
// every line is said with its own date, so no date is claimed for a contract as a whole.
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { dateText, monthText } from "@/clients/products";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

type Month = components["schemas"]["DecisionMonth"];
type Row = components["schemas"]["ManagerDecision"];
type Line = Row["lines"][number];

const FILTERS = ["all", "release", "grace", "free", "waiver", "trust", "reversal"] as const;
type Filter = (typeof FILTERS)[number];
const FOLD = 3; // lines; a longer decision lists them on asking
const BACK = 12; // months offered before this one, and more as "Previous month" goes further

const session = useSession();
const clientLinks = computed(() => session.person?.permissions.has("contracts.client.read") ?? false);

const found = ref<Month | null>(null);
const month = ref(""); // "" until the server says which month this is
const filter = ref<Filter>("all");
const failed = ref(false);
const loading = ref(true);
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  loading.value = true;
  let data: Month | undefined;
  try {
    data = (await api.GET("/api/manager-decisions", { params: { query: month.value ? { month: month.value } : {} } }))
      .data;
  } catch {
    data = undefined;
  }
  if (mine !== asked) return; // an older month, arriving late
  loading.value = false;
  if (data) {
    found.value = data;
    month.value = data.month;
  } else failed.value = true;
}
onMounted(read);

function show(wanted: string): void {
  month.value = wanted;
  void read();
}
/** "2027-01" and so on, `by` months away. */
function shifted(from: string, by: number): string {
  const [year, number] = from.split("-").map(Number) as [number, number];
  return new Date(Date.UTC(year, number - 1 + by, 1)).toISOString().slice(0, 7);
}
const named = (one: string) => monthText(`${one}-01`);
const months = computed(() => {
  const now = found.value?.this_month;
  if (!now) return [];
  const last = shifted(now, -BACK);
  const all: string[] = [];
  for (let one = now; one >= (month.value && month.value < last ? month.value : last); one = shifted(one, -1)) {
    all.push(one);
  }
  return all;
});

const rows = computed(() => (found.value?.rows ?? []).filter((row) => filter.value === "all"
  || row.decision === filter.value));
const count = (one: Filter) => (found.value?.rows ?? []).filter((row) => one === "all" || row.decision === one).length;

const shortDay = (day: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })
  .format(new Date(`${day}T00:00:00Z`));
function lineText(line: Line): string {
  const what = `${line.site_name} · ${line.product_name}`;
  if (line.no_days) return t("decisions.noDays", { what });
  return line.end_date ? t("decisions.until", { what, date: dateText(line.end_date) })
    : t("decisions.noEnd", { what });
}
const CELL = "block min-w-0 break-words py-0.5 md:table-cell md:px-3 md:py-3 md:align-top md:first:pl-4 md:last:pr-4";
</script>

<template>
  <p class="mb-4 text-ink-muted">
    {{ t("decisions.text") }}
  </p>
  <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
    <div
      class="card inline-flex max-w-full flex-wrap gap-1 p-1"
      role="group"
      :aria-label="t('decisions.filterLabel')"
    >
      <button
        v-for="one in FILTERS"
        :key="one"
        type="button"
        :aria-pressed="filter === one"
        :class="['btn btn-quiet btn-row', filter === one && 'bg-brand-wash text-brand-ink']"
        @click="filter = one"
      >
        {{ t(`decisions.filter.${one}`) }}
        <span
          v-if="!loading && !failed"
          class="text-ink-muted"
        >{{ count(one) }}</span>
      </button>
    </div>
    <div
      v-if="found"
      class="flex flex-wrap items-center gap-2"
    >
      <label class="flex items-center gap-2 text-sm text-ink-muted">
        {{ t("decisions.month") }}
        <select
          :value="month"
          class="field w-auto"
          @change="show(($event.target as HTMLSelectElement).value)"
        >
          <option
            v-for="one in months"
            :key="one"
            :value="one"
          >{{ named(one) }}</option>
        </select>
      </label>
      <button
        type="button"
        class="btn btn-outline"
        @click="show(shifted(month, -1))"
      >
        {{ t("decisions.previous") }}
      </button>
    </div>
  </div>
  <ErrorState
    v-if="failed"
    @retry="read()"
  />
  <LoadingState v-else-if="loading || !found" />
  <div
    v-else-if="rows.length === 0"
    data-testid="decisions-empty"
  >
    <EmptyState
      :title="t(found.rows.length ? 'decisions.noneKind' : 'decisions.none', { month: named(found.month) })"
      :text="t('decisions.noneText')"
    />
    <div
      v-if="found.month !== found.this_month"
      class="flex justify-center"
    >
      <button
        type="button"
        class="btn btn-outline"
        @click="show(found.this_month)"
      >
        {{ t("decisions.back", { month: named(found.this_month) }) }}
      </button>
    </div>
  </div>
  <div
    v-else
    class="card overflow-hidden"
  >
    <table
      role="table"
      :aria-label="t('decisions.table')"
      class="block w-full border-collapse text-left text-text md:table"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="head in (['date', 'decision', 'what', 'reason', 'by'] as const)"
            :key="head"
            role="columnheader"
            scope="col"
            class="table-head first:pl-4"
          >
            {{ t(`decisions.head.${head}`) }}
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="row in rows"
          :key="row.id"
          role="row"
          class="flex flex-col border-b border-fv-line px-4 py-3 last:border-b-0 md:table-row md:p-0"
        >
          <td
            role="cell"
            :class="[CELL, 'whitespace-nowrap max-md:text-sm max-md:text-ink-muted']"
          >
            {{ shortDay(row.day) }}
          </td>
          <td
            role="cell"
            :class="[CELL, 'max-md:font-semibold']"
          >
            {{ t(`decisions.kind.${row.decision as Exclude<Filter, "all">}`) }}
            <span
              v-if="row.choice"
              class="block text-sm text-ink-muted"
            >{{ t(`decisions.choice.${row.choice as "continued" | "paused"}`) }}</span>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span class="block font-semibold text-ink-strong">
              <RouterLink
                v-if="clientLinks && row.client_id"
                :to="{ name: 'contracts-client', params: { id: row.client_id } }"
                class="link"
              ><bdi>{{ row.client_name }}</bdi></RouterLink>
              <bdi v-else>{{ row.client_name }}</bdi>
            </span>
            <RouterLink
              v-if="row.agreement_id && row.agreement_number"
              :to="{ name: 'contracts-contract', params: { id: row.agreement_id } }"
              class="link text-sm"
            >
              {{ row.agreement_number }}
            </RouterLink>
            <span
              v-if="row.about"
              class="block text-sm"
            ><bdi>{{ row.about }}</bdi></span>
            <component
              :is="row.lines.length > FOLD ? 'details' : 'div'"
              class="text-sm text-ink-muted"
            >
              <summary
                v-if="row.lines.length > FOLD"
                class="cursor-pointer max-md:min-h-11"
              >
                {{ t("decisions.lines", { count: String(row.lines.length) }) }}
              </summary>
              <span
                v-for="(line, at) in row.lines"
                :key="at"
                class="block"
              ><bdi>{{ lineText(line) }}</bdi></span>
            </component>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              class="block"
              dir="auto"
            >{{ row.reason }}</span>
          </td>
          <td
            role="cell"
            :class="[CELL, 'max-md:text-sm max-md:text-ink-muted']"
          >
            <bdi>{{ row.by ?? t("contractPage.unknownName") }}</bdi>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
