<script setup lang="ts">
// "What is covered": the contract's lines by site. A long contract opens with its first sites only. On a phone,
// products of one site that share their dates, price and cover are listed together above them.
import { computed, ref } from "vue";

import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { dateText, moneyText, periodText, type ContractLine, type ContractPage } from "./contract";
import CoverState from "./CoverState.vue";

const LONG = 12; // lines; above this the sites fold
const OPEN_FIRST = 2;

const props = defineProps<{ contract: ContractPage; editable?: boolean }>();
defineEmits<{ edit: [] }>();

const split = ref(false);
const hasSplit = computed(() => props.contract.pricing === "total" && props.contract.lines.some((l) => l.amount !== null));
const long = computed(() => props.contract.lines.length > LONG);

function price(line: ContractLine): string {
  if (props.contract.pricing === "total" && !split.value) {
    return t(props.contract.total === null ? "contractList.notPriced" : "contractPage.inTotal");
  }
  return line.amount === null ? t("contractList.notPriced") : moneyText(line.amount, props.contract.currency);
}
const dates = (line: ContractLine) => periodText(line.start_date, line.end_date) || t("contractList.noDate");
/** Grace is said beside the line's cover: the contract's own dates stay as they are. */
const grace = (line: ContractLine) => (line.grace_from && line.grace_until
  ? t("grace.onLine", { from: dateText(line.grace_from, "long"), date: dateText(line.grace_until, "long") }) : "");
const alike = (a: ContractLine, b: ContractLine | undefined) =>
  !!b && JSON.stringify([a.cover, grace(a), dates(a), price(a)]) === JSON.stringify([b.cover, grace(b), dates(b), price(b)]);

const sites = computed(() => {
  const found = new Map<string, ContractLine[]>();
  for (const line of props.contract.lines) found.set(line.site_id, [...(found.get(line.site_id) ?? []), line]);
  return [...found].map(([id, lines]) => ({
    id, name: lines[0]!.site_name, lines,
    // The cover of a folded site, when all its lines say the same.
    graced: lines.filter((line) => line.grace_until).length,
    same: lines.every((line) => !line.grace_until && JSON.stringify(line.cover) === JSON.stringify(lines[0]!.cover)) ? lines[0]!.cover : null,
  }));
});
const toggled = ref(new Set<string>());
const isOpen = (id: string, at: number) => !long.value || toggled.value.has(id) !== at < OPEN_FIRST;
function toggle(id: string): void {
  const next = new Set(toggled.value);
  if (!next.delete(id)) next.add(id);
  toggled.value = next;
}
const count = computed(() => {
  const lines = props.contract.lines.length;
  if (lines === 1) return t("contractPage.oneLine");
  return long.value
    ? t("contractPage.linesAtSites", { count: String(lines), sites: String(sites.value.length) })
    : t("contractPage.lines", { count: String(lines) });
});
</script>

<template>
  <section class="card p-4">
    <div class="mb-3 flex flex-wrap items-center gap-3">
      <h3 class="font-semibold text-ink-strong">
        {{ t("contractPage.covered") }}
      </h3>
      <span
        v-if="contract.lines.length"
        class="pill border border-fv-line text-ink-muted"
      >{{ count }}</span>
      <button
        v-if="editable && contract.lines.length"
        type="button"
        class="btn btn-outline btn-row ml-auto"
        @click="$emit('edit')"
      >
        {{ t("editDeal.button") }}
      </button>
      <button
        v-if="hasSplit"
        type="button"
        :class="['btn btn-quiet btn-row', !editable && 'ml-auto']"
        :aria-pressed="split"
        @click="split = !split"
      >
        {{ t(split ? "contractPage.hideSplit" : "contractPage.showSplit") }}
      </button>
    </div>
    <div
      v-if="!contract.lines.length"
      class="py-6 text-center"
    >
      <p class="font-semibold text-ink-strong">
        {{ t("contractPage.noProducts") }}
      </p>
      <p class="text-sm text-ink-muted">
        {{ t("contractPage.noProductsText") }}
      </p>
      <button
        v-if="editable"
        type="button"
        class="btn btn-outline mt-3"
        @click="$emit('edit')"
      >
        {{ t("editDeal.add") }}
      </button>
    </div>
    <table
      v-else
      class="w-full text-left max-md:block"
    >
      <thead class="max-md:sr-only">
        <tr class="border-b border-fv-line">
          <th class="table-head w-2/5 pl-2">
            {{ t("contractPage.product") }}
          </th>
          <th class="table-head">
            {{ t("contractPage.lineDates") }}
          </th>
          <th class="table-head">
            {{ t("contractPage.price") }}
          </th>
          <th class="table-head">
            {{ t("contractList.cover") }}
          </th>
        </tr>
      </thead>
      <tbody
        v-for="(site, at) in sites"
        :key="site.id"
        class="max-md:mb-3 max-md:block max-md:border-b max-md:border-fv-line max-md:pb-3 max-md:last:mb-0 max-md:last:border-b-0"
      >
        <tr class="max-md:block">
          <th
            :colspan="long && !isOpen(site.id, at) && site.same ? 3 : 4"
            class="bg-bg-subtle px-2 py-2 font-semibold wrap-anywhere text-ink-strong max-md:block max-md:bg-transparent max-md:px-0"
            scope="colgroup"
          >
            <button
              v-if="long"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2 text-left max-md:min-h-11"
              :aria-expanded="isOpen(site.id, at)"
              @click="toggle(site.id)"
            >
              <AppIcon
                name="chevron"
                :class="['size-3.5! shrink-0', isOpen(site.id, at) ? '-rotate-90' : 'rotate-180']"
              />
              <bdi>{{ site.name }}</bdi>
              <span class="text-sm font-normal whitespace-nowrap text-ink-muted">{{ site.lines.length === 1
                ? t("contractPage.siteOneProduct")
                : t("contractPage.siteProducts", { count: String(site.lines.length) }) }}</span>
              <span
                v-if="site.graced && !isOpen(site.id, at)"
                class="text-sm whitespace-nowrap text-fv-area-green-ink"
              >{{ t("grace.atSite") }}</span>
            </button>
            <bdi v-else>{{ site.name }}</bdi>
          </th>
          <td
            v-if="long && !isOpen(site.id, at) && site.same"
            class="bg-bg-subtle px-2 py-2 max-md:block max-md:bg-transparent max-md:px-0"
          >
            <CoverState :cover="site.same" />
          </td>
        </tr>
        <template v-if="isOpen(site.id, at)">
          <tr
            v-for="(line, i) in site.lines"
            :key="line.id"
            data-testid="contract-line"
            class="border-b border-fv-line align-top last:border-b-0 max-md:block max-md:border-b-0"
          >
            <td class="px-2 py-3 wrap-anywhere max-md:block max-md:px-0 max-md:py-1">
              <bdi>{{ line.product_name }}</bdi>
            </td>
            <td
              :class="['px-2 py-3 max-md:inline max-md:p-0 max-md:text-sm max-md:text-ink-muted',
                       alike(line, site.lines[i + 1]) && 'max-md:hidden!']"
            >
              {{ dates(line) }}
            </td>
            <td
              :class="['px-2 py-3 wrap-anywhere max-md:inline max-md:p-0 max-md:text-sm max-md:text-ink-muted',
                       alike(line, site.lines[i + 1]) && 'max-md:hidden!']"
            >
              <span class="md:hidden"> · </span>{{ price(line) }}
            </td>
            <td
              :class="['px-2 py-3 max-md:block max-md:px-0 max-md:py-1', alike(line, site.lines[i + 1]) && 'max-md:hidden!']"
            >
              <p
                v-if="grace(line)"
                class="text-sm font-semibold text-fv-area-green-ink"
                data-testid="line-grace"
              >
                {{ grace(line) }}
              </p>
              <p
                v-if="grace(line)"
                class="mt-1 text-sm text-ink-muted"
              >
                {{ t("grace.lineTerm") }}
              </p>
              <CoverState :cover="line.cover" />
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </section>
</template>
