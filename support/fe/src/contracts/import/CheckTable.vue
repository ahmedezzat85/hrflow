<script setup lang="ts">
// The check table of the import preview: one line for each row of the spreadsheet. Names may be Arabic (bdi).
// On a phone each row is a card; the table roles are written out because the cards change how rows are drawn.
import { t } from "@/i18n";

import { dates, grace, price, problem, statusNotes, type Row } from "./preview";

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

const CELL = "block py-1 wrap-anywhere md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const CELL_LABEL = "block text-xs font-semibold text-ink-muted md:hidden"; // the column heading, on a card
const HEAD = "table-head first:pl-4 last:pr-4";
const SMALL = "block text-xs text-ink-muted";
</script>

<template>
  <div class="card overflow-x-auto">
    <table
      role="table"
      class="block w-full border-collapse md:table"
      :aria-label="t('import.checkHeading')"
    >
      <thead
        role="rowgroup"
        class="max-md:sr-only"
      >
        <tr role="row">
          <th
            v-for="head in (['row', 'clientSite', 'product', 'situation', 'datesPrice', 'result'] as const)"
            :key="head"
            role="columnheader"
            scope="col"
            :class="HEAD"
          >
            {{ t(`import.${head}`) }}
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="row in rows"
          :key="row.number"
          role="row"
          :data-row="row.number"
          class="block border-t border-fv-line p-4 first:border-t-0 md:table-row md:p-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-normal max-md:text-xs max-md:text-ink-muted']"
          >
            <span class="md:hidden">{{ `${t("import.row")} ` }}</span>{{ row.number }}
          </th>
          <td
            role="cell"
            :class="[CELL, 'md:w-1/5']"
          >
            <span class="block font-semibold text-ink-strong">
              <bdi v-if="row.client">{{ row.client }}</bdi><template v-else>{{ t("import.clientEmpty") }}</template>
            </span>
            <span :class="SMALL">
              <bdi v-if="row.site">{{ row.site }}</bdi><template v-else>{{ t("import.siteEmpty") }}</template>
            </span>
            <span
              v-if="row.file_client || row.file_site"
              :class="SMALL"
            >
              {{ t("import.inFile") }} <bdi v-if="row.file_client">{{ row.file_client }}</bdi>
              <template v-if="row.file_client && row.file_site"> / </template>
              <bdi v-if="row.file_site">{{ row.file_site }}</bdi>
            </span>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="CELL_LABEL"
            >{{ t("import.product") }}</span>
            <bdi v-if="row.product">{{ row.product }}</bdi>
            <span
              v-else
              class="text-ink-muted"
            >{{ t("import.productEmpty") }}</span>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="CELL_LABEL"
            >{{ t("import.situation") }}</span>
            {{ row.situation }}
            <span v-if="row.reference">(<bdi>{{ row.reference }}</bdi>)</span>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="CELL_LABEL"
            >{{ t("import.datesPrice") }}</span>
            <span class="block">{{ dates(row) }}</span>
            <span
              v-if="grace(row)"
              class="block"
            >{{ grace(row) }}</span>
            <span :class="SMALL">{{ price(row) }}</span>
          </td>
          <td
            role="cell"
            :class="[CELL, 'md:w-1/5']"
          >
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
