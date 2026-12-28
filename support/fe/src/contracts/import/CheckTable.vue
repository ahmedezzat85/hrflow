<script setup lang="ts">
// The check table of the import preview: one line for each row of the spreadsheet. Names may be Arabic (bdi).
import { t } from "@/i18n";

import { dates, price, problem, statusNotes, type Row } from "./preview";

defineProps<{ rows: Row[] }>();

const TONES: Record<string, string> = {
  error: "bg-fv-area-danger-bg text-fv-area-danger-ink",
  ready: "bg-fv-area-green-bg text-fv-area-green-ink",
  waits_for_manager: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  changed: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  not_covered_yet: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  already_here: "border border-fv-line text-ink-muted",
  no_cover: "border border-fv-line text-ink-muted",
};

type Status = "ready" | "waits_for_manager" | "not_covered_yet" | "already_here" | "changed" | "no_cover";
const label = (row: Row) => t(`import.status.${row.status as Status}`);

const CELL = "border-t border-fv-line px-3 py-2.5 align-middle first:pl-4 last:pr-4 wrap-anywhere";
const HEAD = "table-head first:pl-4 last:pr-4";
const SMALL = "block text-xs text-ink-muted";
</script>

<template>
  <div class="card overflow-x-auto">
    <table
      class="w-full border-collapse"
      :aria-label="t('import.checkHeading')"
    >
      <thead>
        <tr>
          <th
            v-for="head in (['row', 'clientSite', 'product', 'situation', 'datesPrice', 'result'] as const)"
            :key="head"
            scope="col"
            :class="HEAD"
          >
            {{ t(`import.${head}`) }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="row.number"
          :data-row="row.number"
        >
          <th
            scope="row"
            :class="[CELL, 'text-left font-normal']"
          >
            {{ row.number }}
          </th>
          <td :class="[CELL, 'md:w-1/5']">
            <span class="block font-semibold text-ink-strong">
              <bdi v-if="row.client">{{ row.client }}</bdi><template v-else>{{ t("import.clientEmpty") }}</template>
            </span>
            <span :class="SMALL">
              <bdi v-if="row.site">{{ row.site }}</bdi><template v-else>{{ t("import.siteEmpty") }}</template>
            </span>
          </td>
          <td :class="CELL">
            <bdi v-if="row.product">{{ row.product }}</bdi>
            <span
              v-else
              class="text-ink-muted"
            >{{ t("import.productEmpty") }}</span>
          </td>
          <td :class="CELL">
            {{ row.situation }}
            <span v-if="row.reference">(<bdi>{{ row.reference }}</bdi>)</span>
          </td>
          <td :class="CELL">
            <span class="block">{{ dates(row) }}</span>
            <span :class="SMALL">{{ price(row) }}</span>
          </td>
          <td :class="[CELL, 'md:w-1/5']">
            <template v-if="row.status === 'error'">
              <div
                v-for="(found, index) in row.problems"
                :key="index"
                class="mt-1 first:mt-0"
              >
                <span :class="['pill inline-block', TONES.error]">{{ problem(found).label }}</span>
                <span :class="SMALL">{{ problem(found).more }}</span>
              </div>
            </template>
            <template v-else>
              <span :class="['pill inline-block', TONES[row.status]]">{{ label(row) }}</span>
              <span
                v-for="note in statusNotes(row)"
                :key="note"
                :class="SMALL"
              >{{ note }}</span>
            </template>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
