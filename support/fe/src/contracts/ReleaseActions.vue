<script setup lang="ts">
// Early release on a contract's page (CON-5a): a manager starts cover before payment, or answers an officer who asked.
// The window keeps what it opened on and sends that version. If the contract changes, it stops.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, siteSummary, type ContractPage } from "./contract";
import { refusedText, sent } from "./dealSteps";

type State = components["schemas"]["ReleaseState"];
type Mode = "release" | "ask" | "answer";

// `numbered`: shown away from the contract's own page, where each band has to say which contract it is about.
const props = defineProps<{ contract: ContractPage; refresh: () => Promise<ContractPage | null>; numbered?: boolean }>();
const emit = defineEmits<{ unread: [] }>();

const REFUSED: Record<string, () => string> = {
  "already answered": () => t("release.refused.already_answered"),
  "request is out of date": () => t("release.refused.request_is_out_of_date"),
  "nothing to release": () => t("release.refused.nothing_to_release"),
  "already asked": () => t("release.refused.already_asked"),
  "reason is needed": () => t("release.needed"),
};

const id = useId();
const session = useSession();
const may = (permission: string) => session.person?.permissions.has(permission) ?? false;
const mayRelease = computed(() => may("contracts.cover.release"));
const mayAsk = computed(() => !mayRelease.value && may("contracts.agreement.write"));
const running = computed(() => props.contract.status === "agreed" || props.contract.status === "active");

const found = ref<State | null>(null);
const failed = ref(false);
const done = ref<{ title: string; text: string; lines: string[] } | null>(null);
let asked = 0;

async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  if (!running.value) {
    found.value = null;
    return;
  }
  const { data } = await api.GET("/api/agreements/{agreement_id}/release",
    { params: { path: { agreement_id: props.contract.id } } }).catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  found.value = data ?? null;
  failed.value = !data;
}
// Also after another step on this page, which changes the version.
watch(() => [props.contract.id, props.contract.version, props.contract.status], () => void read(), { immediate: true });

const waits = computed(() => (running.value ? found.value?.waiting.length ?? 0 : 0));
const request = computed(() => (waits.value || found.value?.request ? found.value?.request ?? null : null));
/** The one button there is to offer. With a request open a manager answers it, and nobody asks again. */
const action = computed<{ mode: Mode; label: string } | null>(() => {
  if (!running.value) return null;
  if (request.value) return mayRelease.value ? { mode: "answer", label: t("release.answer.button") } : null;
  if (!waits.value) return null;
  if (mayRelease.value) {
    return { mode: "release", label: t(found.value!.started_before ? "release.now.added" : "release.now.button") };
  }
  return mayAsk.value ? { mode: "ask", label: t("release.ask.button") } : null;
});
/** At the top of the page while nothing has started; in its own band when lines wait that were added later. */
const headerAction = computed(() => (request.value || found.value?.started_before ? null : action.value));

/** The day of an answer or a request, where the reader is. */
const day = (at: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" })
  .format(new Date(at));
const name = (by: string | null) => by ?? t("contractPage.unknownName");

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const mode = ref<Mode>("release");
const seen = ref<State | null>(null); // what the window opened on
const reason = ref("");
const busy = ref(false);
const problem = ref("");
const changedByOther = ref(false);
let opening = 0;

const stopped = computed(() => changedByOther.value
  || (!!seen.value && (props.contract.version !== seen.value.version || !running.value)));
const outOfDate = computed(() => !!seen.value?.request?.out_of_date);
/** What the answer "release" starts: the lines the request names, or all that wait when it is out of date. */
const lines = computed(() => {
  const waiting = seen.value?.waiting ?? [];
  return mode.value === "answer" && !outOfDate.value ? waiting.filter((line) => line.asked) : waiting;
});
/** Every line the window's answer touches is named, each with its own day. */
const named = computed(() => lines.value.map((line) => t("release.lineFrom",
  { site: line.site_name, product: line.product_name, date: dateText(line.starts_on, "long") })));
/** Then no one date is true of them all. */
const ownDays = computed(() => new Set(lines.value.map((line) => line.starts_on)).size > 1);
const summary = computed(() => {
  const count = String(lines.value.length);
  const sites = siteSummary([...new Set(lines.value.map((line) => line.site_name))]);
  const whole = !seen.value?.started_before && lines.value.length === seen.value?.waiting.length;
  return [
    { label: t("release.releases"), value: whole ? t("release.whole")
      : lines.value.length === 1 ? t("release.oneLine") : t("release.someLines", { count }) },
    { label: t("release.where"), value: `${count} · ${sites}` },
    { label: t("release.starts"), value: ownDays.value ? t("release.ownDays")
      : lines.value[0] ? dateText(lines.value[0].starts_on, "long") : "" },
  ];
});

async function open(): Promise<void> {
  if (!action.value || !found.value) return;
  opening += 1;
  mode.value = action.value.mode;
  seen.value = found.value;
  reason.value = problem.value = "";
  changedByOther.value = busy.value = false;
  done.value = null;
  await dialog.value?.open();
}

async function submit(keep = false): Promise<void> {
  const shown = seen.value;
  if (busy.value || stopped.value || session.savesBlocked || !shown) return;
  problem.value = "";
  const why = reason.value.trim();
  if (!why) {
    problem.value = t("release.needed");
    return;
  }
  const mine = opening;
  const which = mode.value;
  const params = { path: { agreement_id: props.contract.id } };
  const body = { version: shown.version, reason: why };
  const request_id = which === "answer" ? shown.request?.id : undefined;
  const starts = summary.value[2]!.value;
  const each = ownDays.value;
  const released = named.value;
  busy.value = true;
  const answer = await sent(which === "ask"
    ? api.POST("/api/agreements/{agreement_id}/release/ask", { params, body })
    : keep
      ? api.POST("/api/agreements/{agreement_id}/release/keep-waiting",
        { params, body: { ...body, request_id: request_id! } })
      // An out of date request cannot be accepted: releasing what waits now closes it.
      : api.POST("/api/agreements/{agreement_id}/release",
        { params, body: { ...body, request_id: outOfDate.value ? null : request_id ?? null } }));
  // Whatever the answer, both are read again: the save may be stored all the same.
  const now = await props.refresh();
  await read();
  if (mine !== opening) return;
  busy.value = false;
  if ("ok" in answer) {
    dialog.value?.close();
    if (which !== "ask" && !keep) {
      done.value = { title: t("release.done"), lines: released,
        text: each ? t("release.doneEach") : t("release.doneText", { date: starts }) };
    }
    if (!now) emit("unread");
  } else if ("other" in answer) changedByOther.value = true;
  else if ("problem" in answer) problem.value = answer.problem;
  else {
    const { detail } = answer.refused;
    problem.value = REFUSED[detail]?.() ?? refusedText(answer.refused, props.contract);
  }
}

defineExpose({ action, headerAction, open });
</script>

<template>
  <div class="grid gap-4 empty:hidden">
    <div
      v-if="done"
      role="status"
      class="rounded-lg bg-fv-area-green-bg p-4 text-fv-area-green-ink"
    >
      <p
        v-if="numbered"
        class="text-sm"
      >
        {{ contract.number }}
      </p>
      <p class="font-semibold">
        {{ done.title }}
      </p>
      <p class="text-sm">
        {{ done.text }}
      </p>
      <ul
        v-if="done.lines.length"
        class="text-sm wrap-anywhere"
      >
        <li
          v-for="(each, at) in done.lines"
          :key="at"
        >
          <bdi>{{ each }}</bdi>
        </li>
      </ul>
    </div>
    <div
      v-if="failed"
      class="flex flex-wrap items-center gap-2 text-sm text-ink-muted"
      data-testid="release-unread"
    >
      <p>{{ t("release.unread") }}</p>
      <button
        type="button"
        class="btn btn-link"
        @click="read"
      >
        {{ t("release.again") }}
      </button>
    </div>
    <div
      v-if="request"
      class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink"
      data-testid="release-asked"
    >
      <div class="min-w-0 wrap-anywhere">
        <p
          v-if="numbered"
          class="text-sm"
        >
          {{ contract.number }}
        </p>
        <p class="font-semibold">
          {{ t("release.asked", { name: name(request.by) }) }}
        </p>
        <p class="text-sm">
          {{ day(request.at) }}: <bdi>“{{ request.reason }}”</bdi>
          <template v-if="!mayRelease">
            {{ t("release.managerAnswers") }}
          </template>
        </p>
      </div>
      <button
        v-if="action"
        type="button"
        class="btn btn-fill"
        @click="open"
      >
        {{ action.label }}
      </button>
    </div>
    <div
      v-else-if="found?.kept"
      class="card p-4 wrap-anywhere"
      data-testid="release-kept"
    >
      <p
        v-if="numbered"
        class="text-sm"
      >
        {{ contract.number }}
      </p>
      <p class="font-semibold text-ink-strong">
        {{ t("release.kept") }}
      </p>
      <p class="text-sm">
        {{ name(found.kept.by) }}, {{ day(found.kept.at) }}: <bdi>“{{ found.kept.reason }}”</bdi>
      </p>
    </div>
    <div
      v-if="!request && waits && found?.started_before"
      class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink"
      data-testid="release-added"
    >
      <p class="min-w-0 font-semibold wrap-anywhere">
        <span
          v-if="numbered"
          class="block text-sm font-normal"
        >{{ contract.number }}</span>
        {{ waits === 1 ? t("release.oneWaits") : t("release.waits", { count: String(waits) }) }}
      </p>
      <button
        v-if="action"
        type="button"
        class="btn btn-fill"
        @click="open"
      >
        {{ action.label }}
      </button>
    </div>

    <AppDialog
      ref="dialog"
      icon="lock"
      :title="t(`release.${mode === 'release' ? 'now' : mode}.title`)"
      :text="`${contract.number} · ${contract.client_name}`"
      @closed="opening += 1"
    >
      <form
        :id="`${id}-form`"
        class="grid gap-4"
        data-testid="release-form"
        @submit.prevent="submit()"
      >
        <NotSaved
          v-if="stopped"
          :title="t(changedByOther ? 'conflict.title' : 'dealStep.notSaved')"
          :text="t('dealStep.lookAgain')"
        />
        <NotSaved
          v-if="problem"
          :title="t('dealStep.notSaved')"
          :text="problem"
        />
        <p
          v-if="mode === 'answer' && seen?.request"
          class="wrap-anywhere"
        >
          {{ t("release.asked", { name: name(seen.request.by) }) }}:
          <bdi class="font-semibold text-ink-strong">“{{ seen.request.reason }}”</bdi>
        </p>
        <p
          v-if="mode === 'answer' && outOfDate"
          class="rounded-lg bg-fv-area-ochre-bg p-3 text-sm text-fv-area-ochre-ink"
        >
          {{ t("release.outOfDate") }}
        </p>
        <dl class="flex flex-wrap gap-x-8 gap-y-2 rounded-lg bg-fv-area-ochre-bg p-3">
          <div
            v-for="fact in summary"
            :key="fact.label"
            class="min-w-0"
          >
            <dt class="text-sm text-ink-muted">
              {{ fact.label }}
            </dt>
            <dd class="font-semibold text-ink-strong wrap-anywhere">
              {{ fact.value }}
            </dd>
          </div>
        </dl>
        <ul
          class="grid gap-1 text-sm wrap-anywhere"
          :aria-label="t('release.where')"
        >
          <li
            v-for="(each, at) in named"
            :key="at"
          >
            <bdi>{{ each }}</bdi>
          </li>
        </ul>
        <div>
          <label
            :for="`${id}-reason`"
            class="field-label"
          >{{ t(`release.${mode === 'release' ? 'now' : mode}.why`) }}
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
        <div class="rounded-lg bg-brand-wash p-3">
          <p class="font-semibold text-ink-strong">
            {{ t("dealStep.next") }}
          </p>
          <p class="text-sm">
            {{ t(`release.${mode === 'release' ? 'now' : mode}.next`) }}
          </p>
        </div>
      </form>
      <template #buttons>
        <button
          type="button"
          class="btn btn-quiet"
          @click="dialog?.close()"
        >
          {{ t("client.cancel") }}
        </button>
        <button
          v-if="mode === 'answer'"
          type="button"
          class="btn btn-outline"
          :disabled="busy || stopped"
          @click="submit(true)"
        >
          {{ t("release.answer.keep") }}
        </button>
        <SaveButton
          type="submit"
          :form="`${id}-form`"
          primary
          :disabled="busy || stopped"
        >
          {{ t(`release.${mode === 'release' ? 'now' : mode}.send`) }}
        </SaveButton>
      </template>
    </AppDialog>
  </div>
</template>
