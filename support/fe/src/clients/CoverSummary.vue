<script setup lang="ts">
// Above the products: who is billed, since when, and the tabs that show only one kind of answer.
import { computed } from "vue";

import { t } from "@/i18n";

import type { ClientPage } from "./client";
import { coverGroup, type ClientCover, type CoverFilter } from "./cover";
import { dateText, monthText } from "./products";

const props = defineProps<{ client: ClientPage; cover: ClientCover; billed: boolean }>();
const filter = defineModel<CoverFilter>({ required: true });

const payers = computed(() => (props.billed ? props.cover.billed_to : []));
const firstInstalled = computed(() => props.client.products.map((line) => line.installed_on ?? "").filter(Boolean).sort()[0]);
const facts = computed(() => [
  ...(payers.value.length > 0 ? [{ label: t("cover.billedTo"), value: payers.value.join(", ") }] : []),
  ...(firstInstalled.value ? [{ label: t("cover.firstInstalled"), value: monthText(firstInstalled.value) }] : []),
]);
const tabs = computed(() => {
  const groups = props.cover.lines.map(coverGroup);
  const count = (group: CoverFilter) => groups.filter((g) => group === "all" || g === group).length;
  return ([["all", t("cover.all")], ["not_covered", t("cover.notCovered")], ["to_confirm", t("cover.toConfirm")],
    ["covered", t("cover.covered")]] as const).map(([id, label]) => ({ id, label, count: count(id) }));
});
</script>

<template>
  <dl
    v-if="facts.length > 0"
    class="mt-4 flex flex-col gap-x-10 gap-y-3 card px-4 py-3 md:flex-row md:flex-wrap"
    data-testid="client-facts"
  >
    <div
      v-for="fact in facts"
      :key="fact.label"
      class="min-w-0 break-words"
    >
      <dt class="text-xs text-ink-muted">
        {{ fact.label }}
      </dt>
      <dd class="font-semibold text-ink-strong">
        <bdi>{{ fact.value }}</bdi>
      </dd>
    </div>
  </dl>
  <div
    v-if="cover.lines.length > 0"
    class="mt-4 flex flex-wrap items-center justify-between gap-2"
  >
    <div
      role="group"
      :aria-label="t('cover.show')"
      class="flex flex-wrap gap-1 card p-1"
    >
      <button
        v-for="tab in tabs"
        :key="tab.id"
        type="button"
        :class="['btn btn-row', filter === tab.id ? 'bg-brand-wash text-brand-ink' : 'btn-quiet']"
        :aria-pressed="filter === tab.id ? 'true' : 'false'"
        @click="filter = tab.id"
      >
        {{ tab.label }} <span class="font-bold">{{ tab.count }}</span>
      </button>
    </div>
    <!-- Not named when the client's sites are on different days. -->
    <p
      v-if="cover.day"
      class="text-sm text-ink-muted max-md:hidden"
    >
      {{ t("cover.on", { date: dateText(cover.day) }) }}
    </p>
  </div>
</template>
