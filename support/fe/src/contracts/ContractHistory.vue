<script setup lang="ts">
// What happened to a contract, newest first: who did what, and the days cover started and ended.
import { computed } from "vue";

import en from "@/i18n/en.json";
import { t, type TextKey } from "@/i18n";

import { dateText, type ContractPage } from "./contract";

const props = defineProps<{ history: ContractPage["history"] }>();

const entries = computed(() => {
  // The first step a person took is the contract's saving; what follows changes it. Cover can have started before it.
  const saved = props.history.map((past) => past.kind.startsWith("cover_")).lastIndexOf(false);
  return props.history.map((one, at) => {
    const first = at === saved;
    const kind = one.kind === "deal_saved" && !first ? "deal_changed"
      : one.kind === "agreed" && first ? "saved_agreed" : one.kind;
    const what = t(`contractPage.past.${kind in en.contractPage.past ? kind : "other"}` as TextKey);
    return { on: one.on, billedTo: one.billed_to, note: one.note, text: one.by ? t("contractPage.historyBy", { what, name: one.by }) : what };
  });
});
</script>

<template>
  <section class="card p-4">
    <h3 class="mb-3 font-semibold text-ink-strong">
      {{ t("contractPage.history") }}
    </h3>
    <ol data-testid="contract-history">
      <li
        v-for="(entry, i) in entries"
        :key="i"
        class="flex gap-4 py-1.5"
      >
        <span
          aria-hidden="true"
          class="mt-2 size-2 shrink-0 rounded-full bg-accent"
        />
        <time
          :datetime="entry.on"
          class="w-24 shrink-0 text-sm font-semibold text-ink-strong"
        >{{ dateText(entry.on) }}</time>
        <span class="min-w-0 wrap-anywhere">
          {{ entry.text }}
          <span
            v-if="entry.billedTo"
            class="block text-sm text-ink-muted"
          >{{ t("contractPage.billedTo", { name: entry.billedTo }) }}</span>
          <span
            v-if="entry.note"
            dir="auto"
            class="block text-sm text-ink-muted"
          >{{ entry.note }}</span>
        </span>
      </li>
    </ol>
  </section>
</template>
