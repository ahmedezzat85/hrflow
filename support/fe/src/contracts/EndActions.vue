<script setup lang="ts">
// Ending cover before its date, and cancelling a contract that never started (CON-5b), for a manager. The server says
// what can be done; the window keeps what it opened on and sends that version. If the contract changes, it stops.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, type ContractPage } from "./contract";
import { liveLines, refusedText, sent } from "./dealSteps";

type State = components["schemas"]["EndState"];

const props = defineProps<{ contract: ContractPage; refresh: () => Promise<ContractPage | null> }>();
const emit = defineEmits<{ unread: [] }>();

const REFUSED: Record<string, () => string> = {
  "date before today": () => t("endEarly.refused.date"),
  "date after the end": () => t("endEarly.refused.afterEnd"),
  "nothing to end": () => t("endEarly.refused.nothing"),
  "unknown line": () => t("endEarly.refused.nothing"),
  "cover has started": () => t("endEarly.refused.started"),
  "reason is needed": () => t("endEarly.needed"),
};

const id = useId();
const session = useSession();
const mayEnd = computed(() => session.person?.permissions.has("contracts.cover.release") ?? false);
// "ended" is an active contract whose cover ran out on the dates; grace may still run, so the server is asked.
const running = computed(() => ["agreed", "active", "ended"].includes(props.contract.status));

const found = ref<State | null>(null);
const done = ref<{ title: string; text: string } | null>(null);
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  if (!mayEnd.value || !running.value) {
    found.value = null;
    return;
  }
  const { data } = await api.GET("/api/agreements/{agreement_id}/end",
    { params: { path: { agreement_id: props.contract.id } } }).catch(() => ({ data: undefined }));
  if (mine === asked) found.value = data ?? null;
}
// Also after another step on this page, which changes the version.
watch(() => [props.contract.id, props.contract.version, props.contract.status], () => void read(), { immediate: true });

/** The one button there is to offer: with nothing started the contract is cancelled, else cover is ended. */
const action = computed<{ mode: "end" | "cancel"; label: string } | null>(() => {
  if (!running.value || !found.value) return null;
  if (found.value.can_cancel) return { mode: "cancel", label: t("endEarly.cancel.button") };
  return found.value.lines.length ? { mode: "end", label: t("endEarly.button") } : null;
});

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const mode = ref<"end" | "cancel">("end");
const seen = ref<State | null>(null); // what the window opened on
const whole = ref(true);
const picked = ref<string[]>([]);
const lastDay = ref("");
const reason = ref("");
const busy = ref(false);
const problem = ref("");
const changedByOther = ref(false);
let opening = 0;

const stopped = computed(() => changedByOther.value
  || (!!seen.value && (props.contract.version !== seen.value.version || !running.value)));
const chosen = computed(() => (seen.value?.lines ?? []).filter((line) => whole.value || picked.value.includes(line.line_id)));
/** The latest day any chosen line counts now: a later "last day" would end nothing. */
const latest = computed(() => chosen.value.map((line) => line.ends_on).sort().at(-1) ?? "");
const dayProblem = computed(() => {
  const earliest = seen.value?.earliest_day;
  if (!lastDay.value) return "";
  if (earliest && lastDay.value < earliest) return t("endEarly.early", { date: dateText(earliest, "long") });
  if (latest.value && lastDay.value > latest.value) return t("endEarly.late", { date: dateText(latest.value, "long") });
  return "";
});

const held = computed(() => liveLines(props.contract));
const about = computed(() => {
  const where = `${props.contract.number} · ${props.contract.client_name}`;
  if (mode.value === "end" || !held.value.length) return where;
  const sites = new Set(held.value.map((line) => line.site_id)).size;
  const lines = held.value.length === 1 ? t("contractPage.oneLine")
    : t("contractPage.lines", { count: String(held.value.length) });
  return `${sites === 1 ? lines : t("contractPage.linesAtSites",
    { count: String(held.value.length), sites: String(sites) })} · ${where}`;
});
const freed = () => (held.value.length === 1 ? t("endEarly.cancel.freedOne")
  : t("endEarly.cancel.freed", { count: String(held.value.length) }));
const send = computed(() => {
  if (mode.value === "cancel") return t("endEarly.cancel.send");
  if (whole.value) return t("endEarly.sendWhole");
  return chosen.value.length === 1 ? t("endEarly.sendOne")
    : t("endEarly.send", { count: String(chosen.value.length) });
});

async function open(): Promise<void> {
  if (!action.value || !found.value) return;
  opening += 1;
  mode.value = action.value.mode;
  seen.value = found.value;
  whole.value = true;
  picked.value = [];
  lastDay.value = reason.value = problem.value = "";
  changedByOther.value = busy.value = false;
  done.value = null;
  await dialog.value?.open();
}

/** What the chosen last day does to each chosen line. A line whose cover has not started by then is lost for good. */
const outcomes = computed(() => (!lastDay.value || dayProblem.value ? [] : chosen.value.map((line) => {
  const cancelled = !line.starts_on || line.starts_on > lastDay.value;
  const name = `${line.site_name} · ${line.product_name}`;
  const text = cancelled ? t("endEarly.outcome.cancelled")
    : line.ends_on > lastDay.value ? t("endEarly.outcome.shortened", { date: dateText(lastDay.value, "long") })
      : t("endEarly.outcome.unchanged", { date: dateText(line.ends_on, "long") });
  return { id: line.line_id, name, text, cancelled };
})));
const lost = computed(() => outcomes.value.filter((one) => one.cancelled).length);

async function submit(): Promise<void> {
  const shown = seen.value;
  if (busy.value || stopped.value || session.savesBlocked || !shown) return;
  problem.value = "";
  const why = reason.value.trim();
  const ending = mode.value === "end";
  if (ending && !chosen.value.length) problem.value = t("endEarly.pick");
  else if (ending && !lastDay.value) problem.value = t("endEarly.dayNeeded");
  else if (!why) problem.value = t("endEarly.needed");
  if (problem.value || (ending && dayProblem.value)) return;
  const mine = opening;
  const count = freed();
  const params = { path: { agreement_id: props.contract.id } };
  busy.value = true;
  const answer = await sent(ending
    ? api.POST("/api/agreements/{agreement_id}/end", { params, body: { version: shown.version, reason: why,
      last_day: lastDay.value, line_ids: whole.value ? null : picked.value } })
    : api.POST("/api/agreements/{agreement_id}/cancel", { params, body: { version: shown.version, reason: why } }));
  // Whatever the answer, both are read again: the save may be stored all the same.
  const now = await props.refresh();
  await read();
  if (mine !== opening) return;
  busy.value = false; // a locked window would open again
  if ("ok" in answer) {
    dialog.value?.close();
    // Ending can leave no cover at all: then the contract is cancelled.
    // The answer does not say what became of each line, so nothing is claimed: the page below shows it.
    done.value = !ending || now?.status === "cancelled"
      ? { title: t("endEarly.cancel.done"), text: held.value.length ? count : "" }
      : { title: t("endEarly.done.title"), text: t("endEarly.done.text", { name: session.person?.name ?? "" }) };
    if (!now) emit("unread");
  } else if ("other" in answer) changedByOther.value = true;
  else if ("problem" in answer) problem.value = answer.problem;
  else problem.value = REFUSED[answer.refused.detail]?.() ?? refusedText(answer.refused, props.contract);
}

defineExpose({ action, open });
</script>

<template>
  <div class="empty:hidden">
    <div
      v-if="done"
      role="status"
      class="rounded-lg bg-brand-wash p-4 wrap-anywhere"
      data-testid="end-done"
    >
      <p class="font-semibold text-ink-strong">
        {{ done.title }}
      </p>
      <p class="text-sm">
        {{ done.text }}
      </p>
    </div>

    <AppDialog
      ref="dialog"
      icon="warning"
      :title="t(mode === 'end' ? 'endEarly.title' : 'endEarly.cancel.title')"
      :text="about"
      :locked="busy"
      @closed="opening += 1"
    >
      <form
        :id="`${id}-form`"
        class="grid gap-4"
        data-testid="end-form"
        novalidate
        @submit.prevent="submit()"
      >
        <NotSaved
          v-if="stopped && !busy"
          :title="t(changedByOther ? 'conflict.title' : 'dealStep.notSaved')"
          :text="t('dealStep.lookAgain')"
        />
        <NotSaved
          v-if="problem"
          :title="t('dealStep.notSaved')"
          :text="problem"
        />
        <template v-if="mode === 'end'">
          <fieldset class="flex min-w-0 flex-wrap gap-x-6 gap-y-2">
            <legend class="field-label">
              {{ t("endEarly.what") }}
            </legend>
            <label class="flex min-h-7 cursor-pointer items-center gap-2 max-md:min-h-11">
              <input
                v-model="whole"
                type="radio"
                :name="`${id}-what`"
                :value="true"
              >
              {{ t("endEarly.whole") }}
            </label>
            <label class="flex min-h-7 cursor-pointer items-center gap-2 max-md:min-h-11">
              <input
                v-model="whole"
                type="radio"
                :name="`${id}-what`"
                :value="false"
              >
              {{ t("endEarly.some") }}
            </label>
          </fieldset>
          <ul
            v-if="!whole"
            class="grid gap-2 sm:grid-cols-2"
            :aria-label="t('endEarly.some')"
          >
            <li
              v-for="line in seen?.lines"
              :key="line.line_id"
              class="min-w-0"
            >
              <label
                :class="['flex h-full cursor-pointer items-start gap-3 rounded-lg border p-3 wrap-anywhere',
                         picked.includes(line.line_id) ? 'border-accent bg-accent-soft' : 'border-fv-line']"
              >
                <input
                  v-model="picked"
                  type="checkbox"
                  class="mt-1"
                  :value="line.line_id"
                >
                <span class="min-w-0">
                  <span class="block font-semibold text-ink-strong"><bdi>{{ line.product_name }}</bdi></span>
                  <span class="block text-sm text-ink-muted"><bdi>{{ line.site_name }}</bdi></span>
                </span>
              </label>
            </li>
          </ul>
          <div>
            <label
              :for="`${id}-day`"
              class="field-label"
            >{{ t("endEarly.day") }}
              <span class="field-note">{{ t("client.required") }}</span></label>
            <input
              :id="`${id}-day`"
              v-model="lastDay"
              type="date"
              :min="seen?.earliest_day ?? undefined"
              required
              class="field max-w-64"
              :aria-invalid="!!dayProblem"
              :aria-describedby="`${id}-day-hint`"
            >
            <p
              :id="`${id}-day-hint`"
              class="mt-1 text-sm text-ink-muted"
            >
              {{ t("endEarly.dayHint") }}
            </p>
            <p
              v-if="dayProblem"
              class="mt-1 text-sm text-danger"
              role="alert"
            >
              {{ dayProblem }}
            </p>
          </div>
        </template>
        <template v-if="mode === 'end' && outcomes.length">
          <div
            class="text-sm wrap-anywhere"
            data-testid="end-outcomes"
          >
            <p class="font-semibold text-ink-strong">
              {{ t("endEarly.outcome.title") }}
            </p>
            <ul class="grid gap-1">
              <li
                v-for="one in outcomes"
                :key="one.id"
              >
                <bdi>{{ one.name }}</bdi>: <span :class="one.cancelled && 'font-semibold text-danger'">{{ one.text }}</span>
              </li>
            </ul>
          </div>
          <NotSaved
            v-if="lost"
            :title="t('endEarly.warning.title')"
            :text="lost === 1 ? t('endEarly.warning.one') : t('endEarly.warning.some', { count: String(lost) })"
          />
        </template>
        <div>
          <label
            :for="`${id}-reason`"
            class="field-label"
          >{{ t("endEarly.why") }}
            <span class="field-note">{{ t("client.required") }}</span></label>
          <textarea
            :id="`${id}-reason`"
            v-model="reason"
            rows="3"
            maxlength="2000"
            required
            dir="auto"
            class="field"
            :aria-describedby="`${id}-hint`"
          />
          <p
            :id="`${id}-hint`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("release.hint") }}
          </p>
        </div>
        <p
          v-if="mode === 'end'"
          class="rounded-lg bg-brand-wash p-3 text-sm"
        >
          {{ t("endEarly.refunds") }}
        </p>
        <div
          v-else
          class="rounded-lg bg-brand-wash p-3 text-sm"
        >
          <p class="font-semibold text-ink-strong">
            {{ t("dealStep.next") }}
          </p>
          <p>{{ t("endEarly.cancel.next") }}</p>
          <p v-if="held.length">
            {{ freed() }}
          </p>
          <p>{{ t("endEarly.cancel.refunds") }}</p>
        </div>
      </form>
      <template #buttons>
        <button
          type="button"
          class="btn btn-quiet"
          :disabled="busy"
          @click="dialog?.close()"
        >
          {{ t(mode === "end" ? "client.cancel" : "endEarly.cancel.keep") }}
        </button>
        <SaveButton
          type="submit"
          :form="`${id}-form`"
          primary
          :disabled="busy || stopped || (mode === 'end' && (!chosen.length || !!dayProblem))"
        >
          {{ send }}
        </SaveButton>
      </template>
    </AppDialog>
  </div>
</template>
