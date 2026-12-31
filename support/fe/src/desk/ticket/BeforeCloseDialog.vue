<script setup lang="ts">
// "Before you close": what a ticket still misses before it can be resolved (OPS-2, proposal D). Made as a list, so
// that what else a ticket must have joins it as a row.
import { computed, ref } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { Sessions } from "./sessions";
import type { TicketPage } from "./ticket";

const props = defineProps<{
  ticket: TicketPage; sessions: Sessions | null; save: string; problem: string; versionAsked: boolean;
}>();
const emit = defineEmits<{ version: []; report: []; again: [] }>();

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const needed = computed(() => props.versionAsked && (!props.sessions?.versions || props.sessions.versions.missing));
const critical = computed(() => props.ticket.priority === "critical");
const unwritten = computed(() => critical.value && !props.ticket.around.has_report);
const missing = computed(() => Number(needed.value) + Number(unwritten.value));

defineExpose({ open: () => dialog.value?.open(), close: () => dialog.value?.close() });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('beforeClose.title')"
    :text="ticket.number"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="before-close"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <div
        v-if="missing"
        class="rounded-xl border border-danger bg-danger-soft p-4 text-danger"
      >
        <p class="font-semibold">
          {{ t(missing > 1 ? "beforeClose.missingTwo" : "beforeClose.missing") }}
        </p>
        <p class="text-md">
          {{ t("beforeClose.stays") }}
        </p>
      </div>
      <ul class="flex flex-col divide-y divide-fv-line">
        <li
          v-if="versionAsked"
          class="flex flex-wrap items-center gap-3 py-3"
        >
          <div class="min-w-0 grow">
            <p class="font-semibold text-ink-strong">
              {{ t("beforeClose.version") }}
            </p>
            <p class="text-sm text-ink-muted">
              {{ !needed ? t("beforeClose.recorded")
                : sessions?.versions ? t("beforeClose.versionText") : t("session.productFirst") }}
            </p>
          </div>
          <button
            v-if="needed && sessions?.versions"
            type="button"
            class="btn btn-outline"
            @click="emit('version')"
          >
            {{ t("session.version.save") }}
          </button>
        </li>
        <li
          v-if="critical"
          class="flex flex-wrap items-center gap-3 py-3"
        >
          <div class="min-w-0 grow">
            <p class="font-semibold text-ink-strong">
              {{ t("faults.report.title") }}
            </p>
            <p class="text-sm text-ink-muted">
              {{ t(unwritten ? "beforeClose.reportText" : "beforeClose.recorded") }}
            </p>
          </div>
          <button
            v-if="unwritten"
            type="button"
            class="btn btn-outline"
            @click="emit('report')"
          >
            {{ t("faults.report.open") }}
          </button>
        </li>
      </ul>
    </div>
    <template #buttons>
      <button
        type="button"
        class="btn btn-outline"
        @click="dialog?.close()"
      >
        {{ t("ticket.cancel") }}
      </button>
      <SaveButton
        primary
        @click="emit('again')"
      >
        {{ save }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
