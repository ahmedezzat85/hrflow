<script setup lang="ts">
// "Start the free year" (FreeYear, FreeYearDate, FreeYearOver): one year of cover from the installation date, without
// a contract. The date is asked for when the product line has none, and is then saved on it.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { Said } from "./form";
import { freeYearEnd } from "./freeYear";
import { dateText } from "./products";

export interface Start {
  lineId: string;
  version: number;
  installedOn: string | null;
  clientName: string;
  siteName: string;
  productName: string;
}

const props = defineProps<{ maySaveDate: boolean }>();
const emit = defineEmits<{ saved: [said: Said]; stale: [] }>();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const ask = ref<Start | null>(null);
const typed = ref("");
const over = ref<{ installed: string; until: string } | null>(null);
const problem = ref("");
const busy = ref(false);
let request = ""; // one for each window: sending again starts no second year
let opening = 0; // an answer that comes after its window was left changes no later window

function open(to: Start): void {
  ask.value = to;
  typed.value = problem.value = "";
  over.value = null;
  busy.value = false;
  request = crypto.randomUUID();
  opening += 1;
  void dialog.value?.open();
}
defineExpose({ open });

const starts = computed(() => ask.value?.installedOn ?? typed.value);
const where = computed(() => (ask.value ? `${ask.value.clientName} · ${ask.value.siteName} · ${ask.value.productName}` : ""));
const missing = computed(() => !ask.value?.installedOn && !props.maySaveDate);

const REFUSED = {
  "has had cover": "freeYear.hadCover",
  "earlier cover unclear": "freeYear.unclear",
  "support is included": "freeYear.included",
  "installation date out of range": "freeYear.outOfRange",
  "installation date differs": "freeYear.stale",
  "installation date needed": "freeYear.stale",
  "already saved otherwise": "freeYear.stale",
} as const;

async function save(): Promise<void> {
  const to = ask.value;
  if (!to || busy.value || missing.value) return;
  if (!starts.value) {
    problem.value = t("freeYear.needsDate");
    return;
  }
  const mine = opening;
  busy.value = true;
  problem.value = "";
  let status = 0;
  let error: { detail?: unknown; installed_on?: string | null; free_until?: string | null } | undefined;
  let from = "";
  let until = "";
  try {
    const answer = await api.POST("/api/contracts/free-year", { body: { id: request, line_id: to.lineId,
      version: to.version, installed_on: to.installedOn ? null : typed.value } });
    status = answer.response.status;
    from = answer.data?.start_date ?? "";
    until = answer.data?.end_date ?? "";
    error = answer.error as typeof error;
  } catch {
    status = 0; // No answer: it may or may not be saved. The same window can be sent again.
  }
  const here = mine === opening;
  if (here) busy.value = false;
  if (until) {
    if (here) dialog.value?.close();
    // The year may not have begun yet, so the days are said, not that the product is covered.
    emit("saved", { title: t("freeYear.saved"), text: t("freeYear.savedText",
      { site: to.siteName, product: to.productName, from: dateText(from), to: dateText(until) }) });
    return;
  }
  const why = String(error?.detail);
  const stale = status === 409 || status === 404 || why in REFUSED;
  if (stale) emit("stale");
  if (!here) return;
  if (why === "free year is over" && error?.installed_on && error.free_until) {
    over.value = { installed: error.installed_on, until: error.free_until };
    return;
  }
  const known = REFUSED[why as keyof typeof REFUSED];
  problem.value = t(known ?? (status === 409 || status === 404 ? "freeYear.stale" : "freeYear.failed"));
}
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="over ? 'warning' : 'edit'"
    :title="t(over ? 'freeYear.overTitle' : 'freeYear.title')"
    :text="where"
  >
    <div
      v-if="over"
      class="flex flex-col gap-4"
    >
      <div
        role="alert"
        class="rounded-lg bg-warning-soft p-4"
      >
        <p class="font-semibold text-warning">
          {{ t("freeYear.cannot") }}
        </p>
        <p class="text-sm">
          {{ t("freeYear.wouldHaveEnded", { installed: dateText(over.installed), until: dateText(over.until) }) }}
        </p>
      </div>
      <p>{{ t("freeYear.makeContract") }}</p>
    </div>
    <form
      v-else-if="ask"
      :id="id"
      class="flex flex-col gap-4"
      @submit.prevent="save"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('freeYear.notSaved')"
        :text="problem"
      />
      <template v-if="ask.installedOn">
        <div class="rounded-lg border border-fv-line p-3">
          <p class="text-sm text-ink-muted">
            {{ t("freeYear.free") }}
          </p>
          <p class="text-lg font-bold text-ink-strong">
            {{ t("freeYear.period", { from: dateText(ask.installedOn), to: dateText(freeYearEnd(ask.installedOn)) }) }}
          </p>
        </div>
        <p>{{ t("freeYear.fromInstallation", { date: dateText(ask.installedOn) }) }}</p>
      </template>
      <p v-else-if="missing">
        {{ t("freeYear.someoneElse") }}
      </p>
      <label
        v-else
        class="block sm:max-w-[50%]"
      >
        <span class="field-label">{{ t("freeYear.installedOn") }} <span class="field-note">{{ t("client.required") }}</span></span>
        <input
          v-model="typed"
          type="date"
          class="field"
          required
          min="2000-01-01"
          max="2100-12-31"
          :disabled="busy"
          :aria-describedby="`${id}-note`"
        >
        <span
          :id="`${id}-note`"
          class="mt-1 block text-xs text-ink-muted"
        >{{ typed ? t("freeYear.period", { from: dateText(typed), to: dateText(freeYearEnd(typed)) })
          : t("freeYear.notRecorded") }}</span>
      </label>
      <div
        v-if="!missing"
        class="rounded-lg bg-info-soft p-3 text-sm"
      >
        <p class="font-semibold text-ink-strong">
          {{ t("freeYear.next") }}
        </p>
        <ul class="list-disc pl-5">
          <li>{{ t("freeYear.nextCovered") }}</li>
          <li>{{ t("freeYear.nextNoContract") }}</li>
          <li>{{ t("freeYear.nextOnce") }}</li>
        </ul>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t(over ? "freeYear.close" : "freeYear.cancel") }}
      </button>
      <RouterLink
        v-if="over"
        :to="{ name: 'contracts-list' }"
        class="btn btn-fill"
      >
        {{ t("freeYear.toContracts") }}
      </RouterLink>
      <SaveButton
        v-else
        primary
        type="submit"
        :form="id"
        :disabled="busy || missing"
      >
        {{ t("freeYear.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
