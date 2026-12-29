<script setup lang="ts">
// One window for every step on cloud and free cover (CON-13): confirm, refuse, give, change, end. Each needs a written
// reason. It says what will happen, including days that stay without cover, before the manager saves.
import { computed, reactive, ref, useId } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dayBefore, refusal, send, type Ask, type Typed } from "./directCover";
import type { Said } from "./form";
import { dateText } from "./products";

const emit = defineEmits<{ saved: [said: Said]; stale: [] }>();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const ask = ref<Ask | null>(null);
const typed = reactive<Typed>({ id: "", start: "", end: "", why: "", checked: "" });
const problem = ref("");
const busy = ref(false);
let opening = 0; // an answer that comes after the window was closed or opened again changes nothing in it

/** Start empty each time; `to` changes the step inside the open window (Refuse, End cover). */
function fill(to: Ask): void {
  ask.value = to;
  Object.assign(typed, { id: crypto.randomUUID(), why: "", checked: "", start: "", end: "" });
  if (to.mode === "give") typed.start = to.line!.today;
  if (to.mode === "confirm" || to.mode === "change") typed.start = to.cover!.start_date;
  if (to.mode === "change") typed.end = to.cover!.end_date ?? "";
  if (to.mode === "end") typed.end = to.today ?? "";
  problem.value = "";
  busy.value = false;
  opening++;
}

function open(to: Ask): void {
  fill(to);
  void dialog.value?.open();
}

defineExpose({ open });

const title = computed(() => {
  const a = ask.value;
  if (!a) return "";
  if (a.mode === "confirm") return t("direct.confirmTitle");
  if (a.mode === "refuse") return t("direct.refuseTitle");
  const cloud = a.kind === "cloud";
  if (a.mode === "give") return t(cloud ? "direct.giveCloudTitle" : "direct.giveFreeTitle");
  if (a.mode === "change") return t(cloud ? "direct.changeCloudTitle" : "direct.changeFreeTitle");
  return t(cloud ? "direct.endCloudTitle" : "direct.endFreeTitle");
});
const where = computed(() => (ask.value ? `${ask.value.clientName} · ${ask.value.siteName} · ${ask.value.productName}` : ""));
const button = computed(() => {
  const mode = ask.value?.mode;
  if (mode === "confirm") return t("direct.confirm");
  if (mode === "refuse") return t("direct.refuse");
  if (mode === "give") return t(ask.value?.kind === "cloud" ? "direct.setCloud" : "direct.giveFree");
  return t(mode === "end" ? "direct.endCover" : "direct.save");
});

const gap = (from: string, to: string) => ({ from: dateText(from), to: dateText(dayBefore(to)) });
/** What will happen; `warn` marks days that will have no cover. */
const next = computed((): { text: string; warn?: boolean }[] => {
  const a = ask.value;
  if (!a) return [];
  const was = a.cover;
  switch (a.mode) {
    case "confirm": return [
      ...(typed.start ? [{ text: t("direct.nextFrom", { date: dateText(typed.start) }) }] : []),
      // Work could start from the day it was added; a later start leaves those days without cover.
      ...(typed.start > was!.start_date ? [{ text: t("direct.gap", gap(was!.start_date, typed.start)), warn: true }] : []),
      { text: t("direct.nextNoContract") },
    ];
    case "refuse": return [{ text: t("direct.nextRefused"), warn: true }, { text: t("direct.nextWork") }];
    case "give": return [{ text: t("direct.nextGive") }, ...(a.kind === "free" ? [{ text: t("direct.nextFree") }] : [])];
    case "change": return [
      ...(typed.start > was!.start_date ? [{ text: t("direct.gapChange", gap(was!.start_date, typed.start)), warn: true }] : []),
      ...(typed.end && (!was!.end_date || typed.end < was!.end_date)
        ? [{ text: t("direct.gapAfter", { date: dateText(typed.end) }), warn: true }] : []),
    ];
    default: return typed.end && typed.end < was!.start_date
      ? [{ text: t("direct.nextCancelled"), warn: true }]
      : [{ text: t("direct.nextEnd"), warn: true }, { text: t("direct.nextHistory") }];
  }
});

function done(a: Ask): Said {
  const cloud = a.kind === "cloud";
  const until = typed.end ? t("direct.until", { date: dateText(typed.end) }) : t("direct.noEnd");
  switch (a.mode) {
    case "confirm": return { title: t("direct.confirmed"), text: typed.start > a.cover!.start_date
      ? t("direct.confirmedLater", { date: dateText(typed.start) }) : t("direct.confirmedText", { client: a.clientName }) };
    case "refuse": return { title: t("direct.refused"), text: t("direct.refusedText") };
    case "give": return { title: t(cloud ? "direct.cloudSet" : "direct.freeGiven"), text: until };
    case "change": return { title: t("direct.saved"), text: until };
    default: return { title: t(cloud ? "direct.cloudEnded" : "direct.freeEnded"), text: typed.end < a.cover!.start_date
      ? t("direct.wasCancelled") : t("direct.lastIs", { date: dateText(typed.end) }) };
  }
}

async function save(): Promise<void> {
  const a = ask.value;
  if (!a || busy.value) return;
  if (!typed.why.trim()) {
    problem.value = t("direct.needsWhy");
    return;
  }
  const mine = opening;
  busy.value = true;
  problem.value = "";
  let status = 0;
  let why: unknown;
  try {
    const answer = await send(a, { ...typed });
    status = answer.response.status;
    why = (answer.error as { detail?: unknown } | undefined)?.detail;
  } catch {
    status = 0; // No answer: it may or may not be saved. The same window can be sent again.
  }
  if (status >= 200 && status < 300) {
    if (mine === opening) dialog.value?.close();
    emit("saved", done(a));
    return;
  }
  const said = refusal(status, why, a.mode);
  if (said.stale) emit("stale");
  if (mine !== opening) return;
  problem.value = said.text;
  busy.value = false;
}
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="ask?.mode === 'refuse' || ask?.mode === 'end' ? 'warning' : 'edit'"
    :title="title"
    :text="where"
    @closed="opening++"
  >
    <form
      v-if="ask"
      :id="id"
      class="flex flex-col gap-4"
      @submit.prevent="save"
    >
      <NotSaved
        v-if="problem"
        :title="t('direct.notSaved')"
        :text="problem"
      />
      <div
        v-if="ask.mode === 'confirm' || ask.mode === 'give' || ask.mode === 'change'"
        class="grid gap-4 sm:grid-cols-2"
      >
        <label class="block">
          <span class="field-label">{{ t(ask.mode === "confirm" ? "direct.started" : "direct.from") }}
            <span class="field-note">{{ t("client.required") }}</span></span>
          <input
            v-model="typed.start"
            type="date"
            class="field"
            required
          >
        </label>
        <label
          v-if="ask.mode !== 'confirm'"
          class="block"
        >
          <span class="field-label">{{ t("direct.ends") }} <span class="field-note">{{ t("client.optional") }}</span></span>
          <input
            v-model="typed.end"
            type="date"
            class="field"
            :aria-describedby="`${id}-ends`"
          >
          <span
            :id="`${id}-ends`"
            class="mt-1 block text-xs text-ink-muted"
          >{{ t("direct.endsNote") }}</span>
        </label>
      </div>
      <label
        v-if="ask.mode === 'end'"
        class="block sm:max-w-[50%]"
      >
        <span class="field-label">{{ t("direct.lastDay") }} <span class="field-note">{{ t("client.required") }}</span></span>
        <input
          v-model="typed.end"
          type="date"
          class="field"
          required
        >
        <span class="mt-1 block text-xs text-ink-muted">{{ t("direct.lastDayNote") }}</span>
      </label>
      <label
        v-if="ask.mode === 'confirm'"
        class="block"
      >
        <span class="field-label">{{ t("direct.checked") }} <span class="field-note">{{ t("client.optional") }}</span></span>
        <input
          v-model="typed.checked"
          type="text"
          maxlength="300"
          class="field"
          :placeholder="t('direct.checkedHint')"
        >
        <span class="mt-1 block text-xs text-ink-muted">{{ t("direct.checkedNote") }}</span>
      </label>
      <label class="block">
        <span class="field-label">{{ t("direct.why") }} <span class="field-note">{{ t("client.required") }}</span></span>
        <textarea
          v-model="typed.why"
          class="field"
          rows="2"
          maxlength="2000"
          required
          :aria-describedby="`${id}-why`"
        />
        <span
          :id="`${id}-why`"
          class="mt-1 block text-xs text-ink-muted"
        >{{ t("direct.whyNote") }}</span>
      </label>
      <div
        v-if="next.length"
        class="rounded-lg bg-info-soft p-3 text-sm"
        data-testid="direct-next"
      >
        <p class="font-semibold text-ink-strong">
          {{ t("direct.next") }}
        </p>
        <ul class="list-disc pl-5">
          <li
            v-for="line in next"
            :key="line.text"
            :class="line.warn && 'font-semibold text-ink-strong'"
          >
            {{ line.text }}
          </li>
        </ul>
      </div>
    </form>
    <template #buttons>
      <button
        v-if="ask?.mode === 'change'"
        type="button"
        class="btn btn-outline mr-auto"
        @click="fill({ ...ask, mode: 'end' })"
      >
        {{ t("direct.endCover") }}
      </button>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("direct.cancel") }}
      </button>
      <button
        v-if="ask?.mode === 'confirm' && ask.mayRefuse"
        type="button"
        class="btn btn-outline"
        @click="fill({ ...ask, mode: 'refuse' })"
      >
        {{ t("direct.refuse") }}
      </button>
      <SaveButton
        primary
        type="submit"
        :form="id"
        :disabled="busy"
      >
        {{ button }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
