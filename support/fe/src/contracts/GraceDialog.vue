<script setup lang="ts">
// Giving grace (CON-5a). The window keeps the covers it opened on and sends their versions; the server has the last
// word. Every cover the one date and reason will be true of is named in it. For grace already given it only says so.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { dateText } from "@/clients/products";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { sent } from "./dealSteps";
import { givenIn, type ClientGrace, type Given, type GraceCover } from "./grace";

const props = defineProps<{ clientName: string; longestDays: number }>();
const days = ref(0); // as when opened: the page reads itself again behind the window
/** `given`: saved, with the days the server says now count. `tried`: something was sent, so what is on the page is read again. */
const emit = defineEmits<{ given: [given: Given[]]; tried: [saved: boolean] }>();

const REFUSED: Record<string, () => string> = {
  "grace already given": () => t("grace.refused.already_given"),
  "grace date not allowed": () => t("grace.refused.date"),
  "already renewed": () => t("grace.refused.renewed"),
  "no grace for this cover": () => t("grace.refused.not_possible"),
  "not the time for grace": () => t("grace.refused.not_possible"),
  "contract was ended": () => t("grace.refused.ended"),
  "reason is needed": () => t("grace.needed"),
};

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const seen = ref<GraceCover[]>([]);
const until = ref("");
const reason = ref("");
const busy = ref(false);
const stopped = ref(false);
const problem = ref("");
let opening = 0;

const first = computed(() => seen.value[0]);
const given = computed(() => first.value?.given ?? null);
// One date for all of them: inside every cover's own days.
const earliest = computed(() => seen.value.map((cover) => cover.earliest_until).sort().at(-1) ?? "");
const latest = computed(() => seen.value.map((cover) => cover.latest_until).sort()[0] ?? "");
const ended = computed(() => first.value?.ended ?? false);
function dayAfter(day: string): string {
  const next = new Date(`${day}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return next.toISOString().slice(0, 10);
}
const subtitle = computed(() => {
  const covers = seen.value;
  const one = covers[0];
  if (!one) return "";
  const what = covers.length === 1
    ? [one.agreement_number, one.site_name, one.product_name]
    : [one.agreement_number, t("grace.lines", { count: String(covers.length) })];
  return [props.clientName, ...what].filter(Boolean).join(" · ");
});
/** The day of the grace that was given, where the reader is. */
const givenOn = (at: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" })
  .format(new Date(at));

async function open(covers: GraceCover[]): Promise<void> {
  if (!covers.length) return;
  opening += 1;
  seen.value = covers;
  days.value = props.longestDays;
  until.value = covers.map((cover) => cover.latest_until).sort()[0]!;
  reason.value = problem.value = "";
  busy.value = stopped.value = false;
  await dialog.value?.open();
}

async function submit(): Promise<void> {
  if (busy.value || stopped.value || session.savesBlocked || given.value) return;
  const why = reason.value.trim();
  problem.value = "";
  if (!until.value || until.value < earliest.value || until.value > latest.value) {
    problem.value = t("grace.refused.date");
    return;
  }
  if (!why) {
    problem.value = t("grace.needed");
    return;
  }
  const mine = opening;
  const covers = seen.value;
  const day = until.value;
  busy.value = true;
  let after: ClientGrace | undefined;
  const answer = await sent(api.POST("/api/grace", { body: {
    covers: covers.map(({ entitlement_id, version }) => ({ entitlement_id, version })), until: day, reason: why,
  } }).then((reply) => {
    after = reply.data;
    return reply;
  }));
  emit("tried", "ok" in answer); // whatever the answer: the save may be stored all the same
  if (mine !== opening) return;
  busy.value = false;
  if ("ok" in answer) {
    dialog.value?.close();
    emit("given", givenIn(covers, after));
  } else if ("other" in answer) stopped.value = true;
  else if ("problem" in answer) problem.value = answer.problem;
  else {
    const text = REFUSED[answer.refused.detail];
    // What was chosen cannot be saved on these covers any more: look again.
    stopped.value = !["grace date not allowed", "reason is needed"].includes(answer.refused.detail);
    problem.value = text?.() ?? t("grace.refused.changed");
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="warning"
    :title="t(given ? 'grace.givenTitle' : 'grace.button')"
    :text="subtitle"
    @closed="opening += 1"
  >
    <div
      v-if="given"
      class="grid gap-3"
      data-testid="grace-used"
    >
      <div class="rounded-lg bg-fv-area-ochre-bg p-3 text-fv-area-ochre-ink">
        <p class="font-semibold">
          {{ t("grace.once") }}
        </p>
        <p class="text-sm wrap-anywhere">
          {{ t("grace.gaveOn", { name: given.by ?? t("contractPage.unknownName"), date: givenOn(given.at) }) }}
        </p>
      </div>
      <ul
        class="grid gap-1 text-sm"
        :aria-label="t('grace.where')"
      >
        <li
          v-for="cover in seen"
          :key="cover.entitlement_id"
          class="wrap-anywhere"
        >
          <bdi>{{ cover.site_name }} · {{ cover.product_name }}</bdi>: {{ t("grace.givenUntil", { date: dateText(cover.given?.until ?? "") }) }}
        </li>
      </ul>
      <p>{{ t("grace.after") }}</p>
    </div>
    <form
      v-else
      :id="`${id}-form`"
      class="grid gap-4"
      data-testid="grace-form"
      novalidate
      @submit.prevent="submit"
    >
      <NotSaved
        v-if="stopped"
        :title="t('dealStep.notSaved')"
        :text="problem || t('dealStep.lookAgain')"
      />
      <NotSaved
        v-else-if="problem"
        :title="t('dealStep.notSaved')"
        :text="problem"
      />
      <dl class="flex flex-wrap gap-x-8 gap-y-2 rounded-lg bg-fv-area-ochre-bg p-3">
        <div class="min-w-0">
          <dt class="text-sm text-ink-muted">
            {{ t(ended ? "grace.ended" : "grace.ends") }}
          </dt>
          <dd class="font-semibold text-ink-strong">
            {{ first ? dateText(first.ends_on) : "" }}
          </dd>
        </div>
        <div class="min-w-0">
          <dt class="text-sm text-ink-muted">
            {{ t("grace.longest") }}
          </dt>
          <dd class="font-semibold text-ink-strong">
            {{ t("grace.days", { count: String(days) }) }}
          </dd>
        </div>
        <div class="min-w-0">
          <dt class="text-sm text-ink-muted">
            {{ t("grace.latest") }}
          </dt>
          <dd class="font-semibold text-ink-strong">
            {{ dateText(latest) }}
          </dd>
        </div>
      </dl>
      <ul
        v-if="seen.length > 1"
        class="grid gap-1 text-sm"
        :aria-label="t('grace.where')"
      >
        <li
          v-for="cover in seen"
          :key="cover.entitlement_id"
          class="wrap-anywhere"
        >
          <bdi>{{ cover.site_name }}</bdi> · <bdi>{{ cover.product_name }}</bdi>
        </li>
      </ul>
      <div>
        <label
          :for="`${id}-until`"
          class="field-label"
        >{{ t("grace.until") }} <span class="field-note">{{ t("client.required") }}</span></label>
        <input
          :id="`${id}-until`"
          v-model="until"
          type="date"
          class="field max-w-56"
          required
          :min="earliest"
          :max="latest"
          :aria-describedby="`${id}-earlier`"
        >
        <p
          :id="`${id}-earlier`"
          class="mt-1 text-sm text-ink-muted"
        >
          {{ t("grace.earlier") }}
        </p>
      </div>
      <div>
        <label
          :for="`${id}-reason`"
          class="field-label"
        >{{ t("grace.why") }} <span class="field-note">{{ t("client.required") }}</span></label>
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
          {{ t("grace.hint") }}
        </p>
      </div>
      <div class="rounded-lg bg-brand-wash p-3">
        <p class="font-semibold text-ink-strong">
          {{ t("dealStep.next") }}
        </p>
        <ul class="text-sm">
          <li>{{ first ? t("grace.noGap", { date: dateText(dayAfter(first.ends_on)) }) : "" }}</li>
          <li>{{ t("grace.oneTime") }}</li>
          <li v-if="!ended">
            {{ t("grace.renewal") }}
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
        {{ t(given ? "clientSearch.close" : "client.cancel") }}
      </button>
      <SaveButton
        v-if="!given"
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || stopped"
      >
        {{ t("grace.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
