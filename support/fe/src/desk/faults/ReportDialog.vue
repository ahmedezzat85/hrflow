<script setup lang="ts">
// The incident report of one ticket (OPS-3). It is written here and copied as text for the client: nothing is sent by
// itself. A text that names another client cannot be saved or copied.
import { computed, reactive, ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { local, reportText, write, type Changed, type ReportPage } from "./faults";

const props = defineProps<{ ticketId: string }>();
const emit = defineEmits<{ saved: []; closed: [] }>();

const TEXTS = [
  ["impact", "faults.report.impact", true], ["timeline", "faults.report.timeline", false],
  ["cause", "faults.report.cause", true], ["fix", "faults.report.fix", true],
  ["follow_up", "faults.report.followUp", false],
] as const satisfies readonly (readonly [string, TextKey, boolean])[];

const uid = useId();
const session = useSession();
const may = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const report = ref<ReportPage | null>(null);
const form = reactive({ impact: "", timeline: "", cause: "", fix: "", follow_up: "", started: "", fixed: "" });
const saving = ref(false);
const problem = ref("");
const other = ref<Changed | null>(null);
const copied = ref(false);

const dirty = computed(() => {
  const saved = report.value;
  return !saved || TEXTS.some(([name]) => form[name].trim() !== saved[name])
    || form.started !== local(saved.started_at) || form.fixed !== local(saved.fixed_at);
});

function fill(saved: ReportPage): void {
  report.value = saved;
  for (const [name] of TEXTS) form[name] = saved[name];
  form.started = local(saved.started_at);
  form.fixed = local(saved.fixed_at);
}

async function read(): Promise<ReportPage | null> {
  const answer = await write(() => api.GET("/api/desk/tickets/{ticket_id}/report", {
    params: { path: { ticket_id: props.ticketId } } }));
  if ("data" in answer) return answer.data;
  problem.value = t("faults.refused.failed");
  return null;
}

async function open(): Promise<void> {
  report.value = null;
  problem.value = "";
  other.value = null;
  copied.value = false;
  await dialog.value?.open();
  const saved = await read();
  if (saved) fill(saved);
}

const moment = (typed: string): string | null => (typed ? new Date(typed).toISOString() : null);

async function save(): Promise<void> {
  problem.value = "";
  other.value = null;
  copied.value = false;
  const saved = report.value;
  if (!saved) return;
  if (!form.impact.trim() || !form.cause.trim() || !form.fix.trim()) {
    problem.value = t("faults.report.needed");
    return;
  }
  saving.value = true;
  const answer = await write(() => api.PUT("/api/desk/tickets/{ticket_id}/report", {
    params: { path: { ticket_id: props.ticketId } },
    body: {
      version: saved.version, impact: form.impact, timeline: form.timeline, cause: form.cause, fix: form.fix,
      follow_up: form.follow_up,
      // A field left as it was read keeps the seconds the field does not show.
      started_at: form.started === local(saved.started_at) ? saved.started_at : moment(form.started),
      fixed_at: form.fixed === local(saved.fixed_at) ? saved.fixed_at : moment(form.fixed),
    },
  }));
  saving.value = false;
  if ("data" in answer) {
    fill(answer.data);
    emit("saved");
  } else if ("changed" in answer) {
    other.value = answer.changed;
    const now = await read(); // what was typed stays; the next save is over what is there now
    if (now) report.value = now;
  } else problem.value = answer.problem;
}

async function copy(): Promise<void> {
  if (!report.value) return;
  try {
    await navigator.clipboard.writeText(reportText(report.value));
    copied.value = true;
  } catch {
    problem.value = t("thread.copyFailed");
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    wide
    :locked="saving"
    :title="t('faults.report.title')"
    :text="report ? [report.number, report.client, report.site].filter(Boolean).join(' · ') : t('faults.report.text')"
    @closed="emit('closed')"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="report-dialog"
    >
      <ChangedByOther
        v-if="other"
        :saved="other"
        :marked="false"
      />
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <p
        v-if="report?.names_other_client.length"
        class="rounded-lg bg-warning-soft p-3 text-md text-warning"
        data-testid="report-names"
      >
        {{ t("faults.report.names", { names: report.names_other_client.join(", ") }) }}
      </p>
      <template v-if="report">
        <p class="text-sm text-ink-muted">
          {{ t("faults.report.about") }} {{ t("ticket.noPatient") }}
        </p>
        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              :for="`${uid}-started`"
              class="field-label"
            >{{ t("faults.report.started") }}</label>
            <input
              :id="`${uid}-started`"
              v-model="form.started"
              type="datetime-local"
              class="field"
              :disabled="!may"
            >
          </div>
          <div>
            <label
              :for="`${uid}-fixed`"
              class="field-label"
            >{{ t("faults.report.fixed") }}</label>
            <input
              :id="`${uid}-fixed`"
              v-model="form.fixed"
              type="datetime-local"
              class="field"
              :disabled="!may"
            >
          </div>
        </div>
        <div
          v-for="[name, label, needed] in TEXTS"
          :key="name"
        >
          <label
            :for="`${uid}-${name}`"
            class="field-label"
          >{{ t(label) }}<span
            v-if="needed"
            aria-hidden="true"
          > *</span></label>
          <textarea
            :id="`${uid}-${name}`"
            v-model="form[name]"
            class="field"
            rows="3"
            maxlength="10000"
            :required="needed"
            :readonly="!may"
          />
        </div>
      </template>
    </div>
    <template #buttons>
      <span
        role="status"
        class="grow text-sm text-success"
      >{{ copied ? t("faults.copied") : "" }}</span>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving"
        @click="dialog?.close()"
      >
        {{ t("faults.close") }}
      </button>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving || !report?.complete || dirty || !!report.names_other_client.length"
        @click="copy"
      >
        {{ t("faults.report.copy") }}
      </button>
      <SaveButton
        v-if="may"
        primary
        :disabled="saving || !report"
        @click="save"
      >
        {{ t("faults.report.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
