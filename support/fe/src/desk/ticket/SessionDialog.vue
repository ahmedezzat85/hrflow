<script setup lang="ts">
// One window for a session: start the timer, end it, type a past one, correct times, or record the version alone
// (OPS-1, OPS-2). The ids are made when the window opens, so a second press saves once.
import { computed, ref, useId, watch } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import SegmentedChoice from "./SegmentedChoice.vue";
import { answered, local, spent, TOOLS, type Answer, type Session, type Sessions, type Tool,
         type VersionChange } from "./sessions";
import type { TicketPage } from "./ticket";

export type Mode = "start" | "end" | "past" | "times" | "version";
type Change = VersionChange["kind"] | "none";

const props = defineProps<{ ticket: TicketPage; sessions: Sessions | null }>();
const emit = defineEmits<{ saved: [sessions: Sessions, mode: Mode, sessionId: string]; closed: [] }>();

const ICONS = { start: "clients", end: "edit", past: "edit", times: "edit", version: "box" } as const;

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const mode = ref<Mode>("start");
const session = ref<Session | null>(null);
const saving = ref(false);
const problem = ref("");
const newId = ref("");
const recordId = ref("");

const agreed = ref(false);
const noPatient = ref(false);
const tool = ref<Tool | "">("remote_desktop");
const contact = ref("");
const summary = ref("");
const change = ref<Change | "">("none");
const system = ref("");
const release = ref("");
const started = ref("");
const ended = ref("");
let asStarted = "";
let asEnded = "";

const versions = computed(() => props.sessions?.versions ?? null);
const withVersion = computed(() => mode.value === "version"
  || (versions.value !== null && (mode.value === "end" || mode.value === "past")));
const withTimes = computed(() => ["end", "past", "times"].includes(mode.value));
const withSummary = computed(() => mode.value === "end" || mode.value === "past");
const running = computed(() => session.value !== null && !session.value.ended_at);

const kinds = computed(() => {
  const found = versions.value;
  if (!found) return [];
  const all: Change[] = mode.value === "version" ? [] : ["none"];
  if (found.may_install || found.systems.length) all.push("first_installation");
  if (found.systems.length) all.push("upgrade", "downgrade");
  return all.map((value) => ({ value, label: t(`session.change.${value}` as TextKey) }));
});
/** An install adds a system where it may; an upgrade or a rollback is of one that is there. */
const systemOptions = computed(() => {
  const found = versions.value;
  if (!found) return [];
  const there = found.systems.map((s) => ({
    value: s.id, label: [s.name || found.product_name, s.number ?? t("session.unknownVersion")].join(" · ") }));
  return change.value === "first_installation" && found.may_install
    ? [{ value: "", label: t("session.newSystem") }, ...there] : there;
});
watch(change, () => (system.value = systemOptions.value[0]?.value ?? ""));

const length = computed(() => {
  if (!started.value) return null;
  const to = ended.value ? new Date(ended.value).getTime() : NaN;
  const seconds = (to - new Date(started.value).getTime()) / 1000;
  return seconds >= 0 ? seconds : null;
});
const forgotten = computed(() => mode.value === "end" && (length.value ?? 0) > 8 * 3600);

const about = computed(() => [props.ticket.number, props.ticket.client?.name].filter(Boolean).join(" · "));
const elsewhere = computed(() => (mode.value === "start" ? props.sessions?.running_elsewhere : null));

async function open(which: Mode, of: Session | null = null): Promise<void> {
  mode.value = which;
  session.value = of;
  newId.value = crypto.randomUUID();
  recordId.value = crypto.randomUUID();
  agreed.value = noPatient.value = false;
  tool.value = "remote_desktop";
  contact.value = props.sessions?.contact_id ?? "";
  summary.value = problem.value = release.value = "";
  change.value = "none";
  if (which === "version") change.value = kinds.value[0]?.value ?? "";
  system.value = systemOptions.value[0]?.value ?? "";
  asStarted = started.value = of ? local(of.started_at) : "";
  asEnded = ended.value = of?.ended_at ? local(of.ended_at) : which === "end" ? local(Date.now()) : "";
  await dialog.value?.open();
}

const iso = (typed: string) => new Date(typed).toISOString();
/** A time left as it was is not sent, so its seconds are kept. */
const typed = (value: string, was: string) => (value && value !== was ? iso(value) : null);

function changed(): VersionChange | null | TextKey {
  if (!withVersion.value || change.value === "none" || change.value === "") return null;
  if (!release.value) return "session.refused.version";
  return { record_id: recordId.value, kind: change.value, release_id: release.value, system_id: system.value };
}

/** The call to make, or the words for what is missing. */
function call(): Promise<Answer> | TextKey {
  const ticket = { ticket_id: props.ticket.id };
  const version = changed();
  if (typeof version === "string") return version;
  if (mode.value === "version") {
    return version ? answered(api.POST("/api/desk/tickets/{ticket_id}/version",
                                       { params: { path: ticket }, body: version }))
      : "session.refused.version";
  }
  if (mode.value === "start") {
    if (!agreed.value || !noPatient.value) return "session.refused.ticks";
    return answered(api.POST("/api/desk/tickets/{ticket_id}/sessions", { params: { path: ticket }, body: {
      id: newId.value, tool: tool.value as Tool, contact_id: contact.value, agreed: true,
      no_patient_screens: true } }));
  }
  if (withSummary.value && !summary.value.trim()) return "session.refused.summary";
  if (mode.value === "past") {
    if (!started.value || !ended.value) return "session.refused.times";
    return answered(api.POST("/api/desk/tickets/{ticket_id}/sessions/past", { params: { path: ticket }, body: {
      id: newId.value, tool: tool.value as Tool, contact_id: contact.value, started_at: iso(started.value),
      ended_at: iso(ended.value), summary: summary.value.trim(), change: version } }));
  }
  const path = { ...ticket, session_id: session.value!.id };
  if (mode.value === "end") {
    return answered(api.POST("/api/desk/tickets/{ticket_id}/sessions/{session_id}/end", {
      params: { path }, body: { started_at: typed(started.value, asStarted), ended_at: typed(ended.value, asEnded),
                                summary: summary.value.trim(), change: version } }));
  }
  if (!started.value || (!running.value && !ended.value)) return "session.refused.times";
  return answered(api.PUT("/api/desk/tickets/{ticket_id}/sessions/{session_id}", {
    params: { path }, body: {
      version: session.value!.version,
      started_at: typed(started.value, asStarted) ?? session.value!.started_at,
      ended_at: running.value ? null : (typed(ended.value, asEnded) ?? session.value!.ended_at) } }));
}

async function save(): Promise<void> {
  problem.value = "";
  const made = call();
  if (typeof made === "string") {
    problem.value = t(made);
    return;
  }
  saving.value = true;
  const answer = await made;
  saving.value = false;
  if ("problem" in answer) {
    problem.value = t(answer.problem);
    return;
  }
  emit("saved", answer.sessions, mode.value, session.value?.id ?? newId.value);
  dialog.value?.close();
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="ICONS[mode]"
    :locked="saving"
    :title="t(`session.${mode}.title` as TextKey)"
    :text="about"
    @closed="emit('closed')"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="session-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <p
        v-if="elsewhere"
        class="rounded-lg bg-warning-soft p-3 text-md text-warning"
      >
        {{ t("session.elsewhere") }}
        <RouterLink
          class="link"
          :to="{ name: 'desk-ticket', params: { id: elsewhere.id } }"
        >
          {{ elsewhere.name }}
        </RouterLink>
      </p>

      <fieldset
        v-if="mode === 'start'"
        class="flex flex-col gap-1.5"
      >
        <legend class="field-label">
          {{ t("session.before") }}
        </legend>
        <label class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2">
          <input
            v-model="agreed"
            type="checkbox"
            class="accent-accent"
          >
          {{ t("session.agreed") }}
        </label>
        <label class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2">
          <input
            v-model="noPatient"
            type="checkbox"
            class="accent-accent"
          >
          {{ t("session.noScreens") }}
        </label>
      </fieldset>

      <SegmentedChoice
        v-if="mode === 'start' || mode === 'past'"
        v-model="tool"
        :label="t('session.how')"
        :options="TOOLS.map((value) => ({ value, label: t(`session.tools.${value}` as TextKey) }))"
      />
      <div v-if="(mode === 'start' || mode === 'past') && sessions?.contacts.length">
        <label
          :for="`${uid}-contact`"
          class="field-label"
        >{{ t("session.with") }}</label>
        <SelectField
          :id="`${uid}-contact`"
          v-model="contact"
          :options="[{ value: '', label: t('session.ticketContact') },
                     ...sessions.contacts.map((c) => ({ value: c.id, label: c.name }))]"
        />
      </div>

      <div v-if="withSummary">
        <label
          :for="`${uid}-summary`"
          class="field-label"
        >{{ t("session.workDone") }}</label>
        <textarea
          :id="`${uid}-summary`"
          v-model="summary"
          class="field"
          rows="3"
          maxlength="2000"
          required
        />
        <p class="text-xs text-ink-muted">
          {{ t("ticket.noPatient") }}
        </p>
      </div>

      <template v-if="withVersion">
        <SegmentedChoice
          v-model="change"
          :label="t('session.changed')"
          :options="kinds"
        />
        <p
          v-if="!kinds.length"
          class="text-md"
        >
          {{ t("session.productFirst") }}
        </p>
        <template v-if="change !== 'none' && change !== ''">
          <div v-if="systemOptions.length > 1">
            <label
              :for="`${uid}-system`"
              class="field-label"
            >{{ t("session.system") }}</label>
            <SelectField
              :id="`${uid}-system`"
              v-model="system"
              :options="systemOptions"
              data-testid="session-system"
            />
          </div>
          <div>
            <label
              :for="`${uid}-release`"
              class="field-label"
            >{{ t("session.installed") }}</label>
            <SelectField
              :id="`${uid}-release`"
              v-model="release"
              :options="[{ value: '', label: t('ticket.choose') },
                         ...(versions?.releases ?? []).map((r) => ({
                           value: r.id, label: r.current ? t('session.current', { number: r.number }) : r.number }))]"
              data-testid="session-release"
            />
            <p class="text-xs text-ink-muted">
              {{ t("session.addedToHistory") }}
            </p>
          </div>
        </template>
      </template>

      <template v-if="withTimes">
        <div>
          <label
            :for="`${uid}-started`"
            class="field-label"
          >{{ t("session.started") }}</label>
          <input
            :id="`${uid}-started`"
            v-model="started"
            type="datetime-local"
            class="field"
            required
          >
        </div>
        <div v-if="!(mode === 'times' && running)">
          <label
            :for="`${uid}-ended`"
            class="field-label"
          >{{ t("session.ended") }}</label>
          <input
            :id="`${uid}-ended`"
            v-model="ended"
            type="datetime-local"
            class="field"
            required
          >
        </div>
        <p
          v-if="forgotten"
          class="rounded-lg bg-warning-soft p-3 text-md text-warning"
        >
          {{ t("session.forgotten") }}
        </p>
        <p
          v-if="length !== null"
          class="rounded-xl bg-info-soft p-4 text-md font-semibold text-info"
          data-testid="session-length"
        >
          {{ spent(length) }}
        </p>
      </template>

      <p
        v-if="mode === 'start'"
        class="rounded-xl bg-info-soft p-4 text-md text-info"
      >
        {{ t("session.startsNow") }}
      </p>
    </div>
    <template #buttons>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving"
        @click="dialog?.close()"
      >
        {{ t("ticket.cancel") }}
      </button>
      <SaveButton
        primary
        :disabled="saving || Boolean(elsewhere)"
        @click="save"
      >
        {{ t(`session.${mode}.save` as TextKey) }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
