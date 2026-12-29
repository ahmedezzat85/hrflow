<script setup lang="ts">
// Every change of the SLA settings in one window (CON-7): a policy (new, edit, confirm, archive) and the support hours
// (edit, confirm). Each needs a written reason. When someone else saved first (409) nothing is stored: the window reads
// again, shows what they saved beside what this person changed, and saves on top of the new version on the next press.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import {
  PRIORITIES, WEEK, clock, dayName, daysText, duration, hoursTyped, minutesOf, refusal, usedBy, zoneName,
  type Policy, type Sla,
} from "./sla";

export type Change =
  | { kind: "new" | "editHours" | "confirmHours" }
  | { kind: "edit" | "confirm" | "archive"; id: string };

const props = defineProps<{ sla: Sla; read: () => Promise<boolean> }>();
const emit = defineEmits<{ saved: [sla: Sla, done: string] }>();

type Field = `${(typeof PRIORITIES)[number]}_${"reply" | "solution"}`;
type Form = Record<Field, string> & { name: string; days: string; from: string; to: string };

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const change = ref<Change>({ kind: "new" });
const form = ref<Form>(formOf());
const before = ref<Form>(formOf()); // as last read
const reason = ref("");
const version = ref(0);
const busy = ref(false);
const problem = ref("");
const saver = ref<components["schemas"]["ChangedByOther"] | null>(null);
const valuesBy = ref<string | null>(null);
const changed = ref<(keyof Form)[]>([]);
let newId = "";
let opened = 0; // an answer that arrives after the window was opened again belongs to the earlier change

const policy = computed<Policy | undefined>(() => {
  const at = change.value;
  return "id" in at ? props.sla.policies.find((one) => one.id === at.id) : undefined;
});
const hours = computed(() => props.sla.hours);
const writesPolicy = computed(() => change.value.kind === "new" || change.value.kind === "edit");
const confirms = computed(() => change.value.kind === "confirm" || change.value.kind === "confirmHours");

function formOf(of?: Policy): Form {
  const sla = props.sla;
  const source = of ?? sla.policies.find((one) => one.is_default);
  const times = Object.fromEntries(PRIORITIES.flatMap((priority) => [
    [`${priority}_reply`, source ? hoursTyped(source.targets[priority].first_reply_minutes) : ""],
    [`${priority}_solution`, source ? hoursTyped(source.targets[priority].solution_minutes) : ""],
  ])) as Record<Field, string>;
  return {
    ...times, name: of?.name ?? "",
    days: WEEK.filter((day) => sla.hours.working_days.includes(day)).join(","),
    from: clock(sla.hours.day_start), to: clock(sla.hours.day_end),
  };
}

const title = computed(() => {
  const name = policy.value?.name ?? "";
  switch (change.value.kind) {
    case "new": return t("sla.newPolicy");
    case "edit": return t("sla.editTitle", { name });
    case "confirm": return t("sla.confirmTitle", { name });
    case "archive": return t("sla.archiveTitle", { name });
    case "editHours": return t("sla.editHours");
    default: return t("sla.confirmHours");
  }
});
const subtitle = computed(() => {
  if (change.value.kind === "archive") return usedBy(policy.value?.used_by ?? 0);
  if (change.value.kind === "editHours") return t("sla.everyPolicy");
  if (change.value.kind === "confirmHours") {
    const { working_days: days, day_start: from, day_end: to, time_zone: zone } = hours.value;
    return t("sla.hoursLine", { days: daysText(days), from: clock(from), to: clock(to), zone: zoneName(zone) });
  }
  return t("sla.policyKind");
});
const next = computed(() => {
  switch (change.value.kind) {
    case "edit": return [t("sla.next.unconfirmed"), t("sla.next.ticketsKeep")];
    case "confirm": return [t("sla.next.promise"), t("sla.next.markGoes")];
    case "confirmHours": return [t("sla.next.markGoes")];
    case "editHours": return [t("sla.next.hoursUnconfirmed")];
    case "archive": return [t("sla.next.keep"), t("sla.next.notChosen")];
    default: return [];
  }
});
const button = computed(() => {
  if (saver.value) return confirms.value ? t("sla.confirm") : t("conflict.saveAgain");
  if (confirms.value) return t("sla.confirm");
  return change.value.kind === "archive" ? t("sla.archive") : t("sla.save");
});

async function open(wanted: Change): Promise<void> {
  opened += 1;
  change.value = wanted;
  form.value = formOf(policy.value);
  before.value = { ...form.value };
  version.value = wanted.kind.endsWith("Hours") ? hours.value.version : policy.value?.version ?? 0;
  if (wanted.kind === "new") newId = crypto.randomUUID();
  reason.value = "";
  busy.value = false;
  forget();
  await dialog.value?.open();
}

function forget(): void {
  problem.value = "";
  saver.value = null;
  valuesBy.value = null;
  changed.value = [];
}

function targets(): components["schemas"]["Targets"] | null {
  const read = {} as components["schemas"]["Targets"];
  for (const priority of PRIORITIES) {
    const first = minutesOf(form.value[`${priority}_reply`]);
    const solved = minutesOf(form.value[`${priority}_solution`]);
    if (first === null || solved === null) return null;
    read[priority] = { first_reply_minutes: first, solution_minutes: solved };
  }
  return read;
}

/** What stops a save before it is sent, in words; "" when nothing does. */
function missing(): string {
  if (writesPolicy.value) {
    if (!form.value.name.trim()) return t("sla.problem.nameNeeded");
    const times = targets();
    if (!times) return t("sla.problem.badTime");
    const long = PRIORITIES.find((p) => times[p].first_reply_minutes > times[p].solution_minutes);
    if (long) {
      return t("sla.problem.replyLonger", {
        priority: t(`sla.priority.${long}`), first: duration(times[long].first_reply_minutes),
        solved: duration(times[long].solution_minutes),
      });
    }
  }
  if (change.value.kind === "editHours") {
    if (!form.value.days) return t("sla.problem.daysNeeded");
    if (!form.value.from || !form.value.to) return t("sla.problem.hoursNeeded");
    if (form.value.from >= form.value.to) return t("sla.problem.endBeforeStart");
  }
  return reason.value.trim() ? "" : t("sla.problem.reasonNeeded");
}

function send() {
  const why = { reason: reason.value };
  const seen = { ...why, version: version.value };
  const at = change.value;
  switch (at.kind) {
    case "new":
      return api.POST("/api/sla/policies", { body: { ...why, id: newId, name: form.value.name, targets: targets()! } });
    case "edit":
      return api.PUT("/api/sla/policies/{policy_id}", {
        params: { path: { policy_id: at.id } }, body: { ...seen, name: form.value.name, targets: targets()! },
      });
    case "confirm":
      return api.POST("/api/sla/policies/{policy_id}/confirm", { params: { path: { policy_id: at.id } }, body: seen });
    case "archive":
      return api.POST("/api/sla/policies/{policy_id}/archive", { params: { path: { policy_id: at.id } }, body: seen });
    case "editHours":
      return api.PUT("/api/sla/hours", {
        body: { ...seen, working_days: form.value.days.split(",").map(Number), day_start: form.value.from,
                day_end: form.value.to },
      });
    case "confirmHours":
      return api.POST("/api/sla/hours/confirm", { body: seen });
  }
}

/** Reads again after someone else saved first, and keeps what this person changed. */
async function readAgain(turn: number, saved: components["schemas"]["ChangedByOther"]): Promise<void> {
  const seen = version.value;
  const loaded = await props.read();
  if (turn !== opened) return;
  if (!loaded) {
    problem.value = t("sla.problem.failed");
    return;
  }
  // A new policy that was saved after all, with other words than the ones now typed: go on as an edit of it.
  if (change.value.kind === "new" && props.sla.policies.some((one) => one.id === newId)) {
    change.value = { kind: "edit", id: newId };
  }
  const onHours = change.value.kind.endsWith("Hours");
  if ("id" in change.value && !policy.value) {
    problem.value = t("sla.problem.isArchived");
    return;
  }
  const now = formOf(policy.value);
  if (change.value.kind !== "new") {
    const kept = keepMine(before.value, now, form.value);
    form.value = kept.form;
    changed.value = kept.changed;
  }
  before.value = now;
  version.value = onHours ? hours.value.version : policy.value?.version ?? 0;
  saver.value = saved;
  valuesBy.value = savedValuesBy(saved, seen, version.value);
}

async function save(): Promise<void> {
  if (busy.value) return;
  const stop = missing();
  if (stop) {
    forget();
    problem.value = stop;
    return;
  }
  const turn = opened;
  const done = change.value.kind === "archive" ? t("sla.done.archived", { name: policy.value?.name ?? "" })
    : change.value.kind === "confirm" ? t("sla.done.confirmed", { name: policy.value?.name ?? "" })
      : change.value.kind === "confirmHours" ? t("sla.done.hoursConfirmed") : "";
  busy.value = true;
  try {
    const { data, error, response } = await send();
    if (data) {
      emit("saved", data, done);
      if (turn === opened) dialog.value?.close();
      return;
    }
    if (turn !== opened) return;
    forget();
    if (response.status === 409) await readAgain(turn, error as components["schemas"]["ChangedByOther"]);
    else {
      problem.value = refusal(response.status, error);
      if (response.status === 404) await props.read();
    }
  } catch {
    if (turn === opened) {
      forget();
      problem.value = t("sla.problem.failed");
    }
  } finally {
    if (turn === opened) busy.value = false;
  }
}

const days = computed({
  get: () => (form.value.days ? form.value.days.split(",").map(Number) : []),
  set: (chosen: number[]) => (form.value.days = WEEK.filter((day) => chosen.includes(day)).join(",")),
});
const shownDays = (value: string) => daysText(value.split(",").map(Number));

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :title="title"
    :text="subtitle"
    :icon="change.kind === 'archive' ? 'box' : 'edit'"
    data-testid="sla-dialog"
  >
    <form
      id="sla-form"
      novalidate
      @submit.prevent="save"
    >
      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-4"
      >
        <ChangedByOther
          v-if="saver"
          :saved="saver"
          :marked="changed.length > 0"
        />
        <NotSaved
          v-if="problem"
          :title="t('sla.problem.title')"
          :text="problem"
        />

        <template v-if="writesPolicy">
          <div>
            <label
              for="sla-name"
              class="field-label"
            >{{ t("sla.name") }}</label>
            <input
              id="sla-name"
              v-model="form.name"
              class="field w-full max-w-64"
              maxlength="60"
              required
            >
            <SavedValue
              v-if="changed.includes('name')"
              :by="valuesBy"
              :value="before.name"
            />
          </div>
          <div
            role="table"
            :aria-label="t('sla.times')"
          >
            <div
              role="row"
              class="grid grid-cols-[5rem_1fr_1fr] gap-3 text-sm font-semibold text-ink-muted"
            >
              <span role="columnheader">{{ t("sla.priorityHead") }}</span>
              <span role="columnheader">{{ t("sla.replyHours") }}</span>
              <span role="columnheader">{{ t("sla.solutionHours") }}</span>
            </div>
            <div
              v-for="priority in PRIORITIES"
              :key="priority"
              role="row"
              class="grid grid-cols-[5rem_1fr_1fr] gap-3 border-t border-fv-line py-2"
            >
              <span
                role="rowheader"
                class="pt-2 font-semibold text-ink-strong"
              >{{ t(`sla.priority.${priority}`) }}</span>
              <span
                v-for="part in (['reply', 'solution'] as const)"
                :key="part"
                role="cell"
                class="min-w-0"
              >
                <input
                  v-model="form[`${priority}_${part}`]"
                  class="field w-full max-w-28"
                  inputmode="decimal"
                  :aria-label="t(`sla.field.${part}`, { priority: t(`sla.priority.${priority}`) })"
                >
                <SavedValue
                  v-if="changed.includes(`${priority}_${part}`)"
                  :by="valuesBy"
                  :value="before[`${priority}_${part}`]"
                />
              </span>
            </div>
          </div>
          <p
            v-if="change.kind === 'new'"
            class="text-sm text-ink-muted"
          >
            {{ t("sla.special") }}
          </p>
        </template>

        <template v-else-if="change.kind === 'editHours'">
          <fieldset>
            <legend class="field-label">
              {{ t("sla.supportDays") }}
            </legend>
            <div class="flex flex-wrap gap-x-4 gap-y-2">
              <label
                v-for="day in WEEK"
                :key="day"
                class="flex items-center gap-2"
              >
                <input
                  v-model="days"
                  type="checkbox"
                  :value="day"
                  class="size-4 accent-accent"
                >
                {{ dayName(day) }}
              </label>
            </div>
            <SavedValue
              v-if="changed.includes('days')"
              :by="valuesBy"
              :value="shownDays(before.days)"
            />
          </fieldset>
          <div class="grid grid-cols-2 gap-3">
            <div
              v-for="end in (['from', 'to'] as const)"
              :key="end"
              class="min-w-0"
            >
              <label
                :for="`sla-${end}`"
                class="field-label"
              >{{ t(`sla.${end}`) }}</label>
              <input
                :id="`sla-${end}`"
                v-model="form[end]"
                type="time"
                class="field w-full"
                required
              >
              <SavedValue
                v-if="changed.includes(end)"
                :by="valuesBy"
                :value="before[end]"
              />
            </div>
          </div>
        </template>

        <template v-else>
          <p v-if="change.kind === 'archive'">
            {{ t("sla.neverDeleted") }}
          </p>
          <ul
            v-if="saver && change.kind === 'confirm' && policy"
            class="text-sm"
          >
            <li
              v-for="priority in PRIORITIES"
              :key="priority"
            >
              {{ t("sla.targetLine", { priority: t(`sla.priority.${priority}`),
                                       first: duration(policy.targets[priority].first_reply_minutes),
                                       solved: duration(policy.targets[priority].solution_minutes) }) }}
            </li>
          </ul>
        </template>

        <div>
          <label
            for="sla-reason"
            class="field-label"
          >{{ t("sla.reason") }}</label>
          <textarea
            id="sla-reason"
            v-model="reason"
            class="field w-full"
            rows="2"
            maxlength="2000"
            required
          />
        </div>

        <div
          v-if="next.length"
          class="rounded-lg bg-brand-wash p-3 text-sm"
        >
          <p class="font-semibold text-ink-strong">
            {{ t("sla.next.title") }}
          </p>
          <p
            v-for="line in next"
            :key="line"
            class="pl-3"
          >
            {{ line }}
          </p>
        </div>
      </fieldset>
    </form>

    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ saver ? t("conflict.discard") : t("sla.cancel") }}
      </button>
      <SaveButton
        primary
        :disabled="busy"
        @click="save"
      >
        {{ button }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
