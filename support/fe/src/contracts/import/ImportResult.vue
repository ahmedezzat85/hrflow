<script setup lang="ts">
// What an import saved (CON-9b). The server counts; this only says it.
import { computed } from "vue";
import { RouterLink } from "vue-router";

import { t, type TextKey } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";

import type { Saved } from "./preview";

const props = defineProps<{ result: Saved; file: string }>();
defineEmits<{ another: [] }>();

const session = useSession();
const mayOpen = computed(() => session.person?.permissions.has("contracts.agreement.read") ?? false);

type Said = "rows" | "covered" | "waits" | "uncovered" | "here" | "changed";
const said = (key: Said, n: number) => t(`import.done.${key}${n === 1 ? "One" : "Many"}` as TextKey, { count: String(n) });

const text = computed(() => {
  const r = props.result;
  const parts = [said("covered", r.covered)];
  if (r.waiting_for_manager) parts.push(said("waits", r.waiting_for_manager));
  // Rows, not clients: another row of the same client, or of the same product, may give cover today.
  if (r.not_covered_yet) parts.push(said("uncovered", r.not_covered_yet));
  if (r.already_here) parts.push(said("here", r.already_here));
  if (r.changed) parts.push(said("changed", r.changed));
  parts.push(t("import.done.noMoney"));
  return parts.join(" ");
});

const cards = computed(() => {
  const r = props.result;
  const forManager = r.waiting_for_manager > 0;
  return [
    { icon: "contracts" as const, count: r.contracts_created, label: "import.done.contracts" as const,
      note: "import.done.contractsNote" as const },
    { icon: "box" as const, count: r.without_contract, label: "import.done.without" as const,
      note: "import.done.withoutNote" as const },
    forManager
      ? { icon: "clock" as const, count: r.waiting_for_manager, label: "import.done.waiting" as const,
        note: "import.done.forManager" as const }
      : { icon: "clock" as const, count: r.not_covered_yet, note: null,
        label: r.not_covered_yet === 1 ? "import.done.noCoverOne" as const : "import.done.noCoverMany" as const },
  ];
});
</script>

<template>
  <div
    role="status"
    data-testid="import-done"
    class="mb-4 flex items-start gap-3 rounded-xl bg-fv-area-teal-bg p-4 text-fv-area-teal-ink"
  >
    <AppIcon name="check" />
    <div class="min-w-0">
      <p class="text-lg font-semibold">
        {{ said("rows", result.imported) }}
      </p>
      <p class="wrap-anywhere">
        {{ text }}
      </p>
    </div>
  </div>
  <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
    <div class="min-w-0">
      <h2 class="text-lg">
        {{ t("import.done.heading") }}
      </h2>
      <p class="text-sm text-ink-muted wrap-anywhere">
        {{ file }}
      </p>
    </div>
    <div class="ml-auto flex flex-wrap gap-3">
      <button
        type="button"
        class="btn btn-outline"
        @click="$emit('another')"
      >
        {{ t("import.done.another") }}
      </button>
      <RouterLink
        v-if="mayOpen"
        :to="{ name: 'contracts-list' }"
        class="btn btn-fill"
      >
        {{ t("import.done.open") }}
      </RouterLink>
    </div>
  </div>
  <ul class="grid gap-3 md:grid-cols-3">
    <li
      v-for="card in cards"
      :key="card.label"
      class="card flex items-start gap-3 p-4"
    >
      <AppIcon :name="card.icon" />
      <div class="min-w-0">
        <p class="text-2xl font-semibold text-ink-strong">
          {{ card.count }}
        </p>
        <p class="font-semibold">
          {{ t(card.label) }}
        </p>
        <p
          v-if="card.note"
          class="text-sm text-ink-muted"
        >
          {{ t(card.note) }}
        </p>
      </div>
    </li>
  </ul>
</template>
