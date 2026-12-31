<script setup lang="ts">
// The one cause report of a shared fault (OPS-3). Its cause and fix go into the report of every ticket. No client is
// named in it, so the copy for clients is the same for each.
import { computed, reactive, ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moment } from "../deadline";
import { causeText, write, type Changed, type FaultPage } from "./faults";

const props = defineProps<{ fault: FaultPage }>();
const emit = defineEmits<{ saved: [page: FaultPage]; changed: [] }>();

const PARTS = [
  ["summary", "faults.cause.summary"], ["cause", "faults.cause.why"], ["fix", "faults.report.fix"],
  ["actions", "faults.cause.actions"],
] as const satisfies readonly (readonly [string, TextKey])[];

const uid = useId();
const session = useSession();
const may = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const form = reactive({ summary: "", cause: "", fix: "", actions: "" });
const version = ref(1);
const saving = ref(false);
const problem = ref("");
const other = ref<Changed | null>(null);
const copied = ref(false);

const dirty = computed(() => PARTS.some(([name]) => form[name].trim() !== props.fault[name]));
const written = computed(() => PARTS.some(([name]) => props.fault[name]));

async function open(): Promise<void> {
  problem.value = "";
  other.value = null;
  copied.value = false;
  version.value = props.fault.version;
  for (const [name] of PARTS) form[name] = props.fault[name];
  await dialog.value?.open();
}

async function save(): Promise<void> {
  problem.value = "";
  other.value = null;
  copied.value = false;
  saving.value = true;
  const answer = await write(() => api.PUT("/api/desk/faults/{fault_id}/report", {
    params: { path: { fault_id: props.fault.id } }, body: { version: version.value, ...form } }));
  saving.value = false;
  if ("data" in answer) {
    version.value = answer.data.version;
    for (const [name] of PARTS) form[name] = answer.data[name];
    emit("saved", answer.data);
  } else if ("changed" in answer) {
    other.value = answer.changed;
    const now = await write(() => api.GET("/api/desk/faults/{fault_id}", {
      params: { path: { fault_id: props.fault.id } } })); // what was typed stays
    if ("data" in now) version.value = now.data.version;
    emit("changed");
  } else problem.value = answer.problem;
}

async function copy(): Promise<void> {
  try {
    await navigator.clipboard.writeText(causeText(props.fault));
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
    :title="t('faults.cause.title')"
    :text="`${fault.number} · ${fault.title}`"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="cause-dialog"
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
        v-if="fault.names_client.length"
        class="rounded-lg bg-warning-soft p-3 text-md text-warning"
      >
        {{ t("faults.report.names", { names: fault.names_client.join(", ") }) }}
      </p>
      <div
        v-for="[name, label] in PARTS"
        :key="name"
      >
        <label
          :for="`${uid}-${name}`"
          class="field-label"
        >{{ t(label) }}</label>
        <textarea
          :id="`${uid}-${name}`"
          v-model="form[name]"
          class="field"
          rows="3"
          maxlength="10000"
          :readonly="!may"
        />
      </div>
      <p class="text-xs text-ink-muted">
        {{ t("faults.cause.about") }} {{ t("faults.noClientNames") }} {{ t("ticket.noPatient") }}
      </p>
      <p
        v-if="fault.since"
        class="rounded-lg bg-info-soft p-3 text-md text-info"
      >
        {{ fault.first_fix_at
          ? t("faults.cause.timelineFixed", { start: moment(fault.since), fix: moment(fault.first_fix_at) })
          : t("faults.cause.timeline", { start: moment(fault.since) }) }}
      </p>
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
        :disabled="saving || !written || dirty || !!fault.names_client.length"
        @click="copy"
      >
        {{ t("faults.cause.copy") }}
      </button>
      <SaveButton
        v-if="may"
        primary
        :disabled="saving"
        @click="save"
      >
        {{ t("faults.report.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
