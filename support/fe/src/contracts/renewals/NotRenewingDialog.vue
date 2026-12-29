<script setup lang="ts">
// "Not renewing" (CON-6): takes lines of one client off the list, with a reason. Cover does not change.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText } from "../contract";
import { siteText, type RenewalLine } from "./renewals";

type TakenOff = components["schemas"]["TakenOff"];

const emit = defineEmits<{ saved: [taken: TakenOff]; stale: [] }>();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const lines = ref<RenewalLine[]>([]);
const about = ref("");
const why = ref("");
const problem = ref("");
const busy = ref(false);
/** What is on the screen is no longer what is stored: nothing more can be sent from this window. */
const stale = ref(false);
let opening = 0; // an answer that comes after the window was closed or opened again changes nothing in it

function open(what: string, chosen: RenewalLine[]): void {
  opening++;
  about.value = what;
  lines.value = chosen;
  why.value = problem.value = "";
  busy.value = stale.value = false;
  void dialog.value?.open();
}
defineExpose({ open });

const WHY: Record<string, "renewals.stop.taken" | "renewals.stop.renewed" | "renewals.stop.gone"> = {
  "already taken off": "renewals.stop.taken",
  "already renewed": "renewals.stop.renewed",
  "not on the list": "renewals.stop.gone",
};

async function save(): Promise<void> {
  if (busy.value || stale.value) return;
  if (!why.value.trim()) {
    problem.value = t("renewals.stop.needsWhy");
    return;
  }
  const mine = opening;
  busy.value = true;
  problem.value = "";
  let status = 0;
  let taken: TakenOff | undefined;
  let detail: unknown;
  try {
    const answer = await api.POST("/api/renewals/not-renewing", { body: { reason: why.value.trim(),
      lines: lines.value.map((line) => ({ entitlement_id: line.entitlement_id, version: line.version,
        agreement_version: line.agreement_version })) } });
    status = answer.response.status;
    taken = answer.data;
    detail = (answer.error as { detail?: unknown } | undefined)?.detail;
  } catch {
    status = 0; // No answer: it may or may not be saved. The same window can be sent again.
  }
  if (mine !== opening) {
    emit("stale");
    return;
  }
  if (taken) {
    dialog.value?.close();
    emit("saved", taken);
    return;
  }
  const known = typeof detail === "string" ? WHY[detail] : undefined;
  stale.value = !!known || status === 409 || status === 404;
  problem.value = t(known ?? (stale.value ? "renewals.stop.changed" : "renewals.stop.failed"));
  if (stale.value) emit("stale");
  busy.value = false;
}

const named = (line: RenewalLine): string => [line.agreement_number ?? t("renewals.stop.noContract"), siteText(line),
  line.product_name, t(line.days_left < 0 ? "renewals.stop.ended" : "renewals.stop.ends",
    { date: dateText(line.ends_on, "long") })].join(" · ");

const next = computed(() => [t("renewals.stop.leaves"), t("renewals.stop.coverSame"), t("renewals.stop.later")]);
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="warning"
    :title="t('renewals.stop.title')"
    :text="about"
    @closed="opening++"
  >
    <form
      :id="id"
      class="flex flex-col gap-4"
      @submit.prevent="save"
    >
      <NotSaved
        v-if="problem"
        :title="t('renewals.stop.notSaved')"
        :text="problem"
      />
      <div>
        <p class="field-label">
          {{ t("renewals.stop.which") }}
        </p>
        <ul
          class="card divide-y divide-fv-line text-sm"
          data-testid="stop-lines"
        >
          <li
            v-for="line in lines"
            :key="line.entitlement_id"
            class="px-3 py-2 wrap-anywhere"
          >
            <bdi>{{ named(line) }}</bdi>
          </li>
        </ul>
      </div>
      <label class="block">
        <span class="field-label">{{ t("renewals.stop.why") }} <span class="field-note">{{ t("client.required") }}</span></span>
        <textarea
          v-model="why"
          class="field"
          rows="2"
          maxlength="2000"
          required
          :disabled="busy || stale"
          :placeholder="t('renewals.stop.hint')"
          :aria-describedby="`${id}-why`"
        />
        <span
          :id="`${id}-why`"
          class="mt-1 block text-xs text-ink-muted"
        >{{ t("renewals.stop.note") }}</span>
      </label>
      <div class="rounded-lg bg-info-soft p-3 text-sm">
        <p class="font-semibold text-ink-strong">
          {{ t("renewals.stop.next") }}
        </p>
        <ul class="list-disc pl-5">
          <li
            v-for="line in next"
            :key="line"
          >
            {{ line }}
          </li>
        </ul>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("renewals.stop.cancel") }}
      </button>
      <SaveButton
        primary
        type="submit"
        :form="id"
        :disabled="busy || stale"
      >
        {{ t("renewals.stop.take") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
