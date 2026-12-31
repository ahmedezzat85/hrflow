<script setup lang="ts">
// The sessions around a ticket's buttons (OPS-1, OPS-2): the session button among them, the running timer, the line
// after a save, the list with the total, and "Before you close".
import { computed, onBeforeUnmount, ref, watch } from "vue";

import { t, type TextKey } from "@/i18n";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import BeforeCloseDialog from "./BeforeCloseDialog.vue";
import SessionDialog, { type Mode } from "./SessionDialog.vue";
import { clock, spent, useTicketSessions, type Session, type Sessions } from "./sessions";
import { send, type Step } from "./step";
import { moment, type TicketPage } from "./ticket";
import TicketActions from "./TicketActions.vue";

const props = defineProps<{ ticket: TicketPage }>();
/** `changed`: a session or a version was saved, so the ticket and its discussion are read again. */
const emit = defineEmits<{ saved: [page: TicketPage]; changed: [] }>();

const session = useSession();
const may = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const { sessions, apart, take } = useTicketSessions(() => props.ticket);
const dialog = ref<InstanceType<typeof SessionDialog> | null>(null);
const before = ref<InstanceType<typeof BeforeCloseDialog> | null>(null);
const after = ref("");
const blocked = ref<Omit<Step, "version"> | null>(null);
const problem = ref("");
let comeBack = false;

const running = computed(() => sessions.value?.sessions.filter((s) => !s.ended_at) ?? []);
const mine = computed(() => running.value.find((s) => s.mine));
const past = computed(() => sessions.value?.sessions.filter((s) => s.ended_at) ?? []);
const working = computed(() => props.ticket.status === "open" || props.ticket.status === "waiting");
const mayStart = computed(() => may.value && sessions.value?.may_start === true);
const mayType = computed(() => mayStart.value && props.ticket.status !== "closed");

const now = ref(Date.now());
const tick = setInterval(() => (now.value = Date.now()), 1000);
onBeforeUnmount(() => clearInterval(tick));
const running_for = (one: Session) => clock((now.value + apart.value - new Date(one.started_at).getTime()) / 1000);

watch(() => props.ticket.id, () => {
  after.value = "";
  blocked.value = null;
});

const open = (mode: Mode, one: Session | null = null) => void dialog.value?.open(mode, one);

function saved(found: Sessions, mode: Mode, sessionId: string): void {
  take(found);
  const one = found.sessions.find((s) => s.id === sessionId);
  after.value = (mode === "end" || mode === "past") && one?.ended_at
    ? t("session.savedText", {
      time: spent((new Date(one.ended_at).getTime() - new Date(one.started_at).getTime()) / 1000),
      total: spent(found.total_seconds) })
    : "";
  emit("changed");
}

function block(step: Omit<Step, "version">): void {
  blocked.value = step;
  problem.value = "";
  void before.value?.open();
}

function recordVersion(): void {
  comeBack = true;
  before.value?.close();
  open("version");
}

function dialogClosed(): void {
  if (!comeBack) return;
  comeBack = false;
  void before.value?.open();
}

/** The step that was refused, sent once more. */
async function again(): Promise<void> {
  if (!blocked.value) return;
  problem.value = "";
  const answer = await send(props.ticket.id, { ...blocked.value, version: props.ticket.version });
  if ("page" in answer) {
    emit("saved", answer.page);
    before.value?.close();
    return;
  }
  if ("changed" in answer) emit("changed");
  problem.value = t("problem" in answer ? answer.problem : "session.refused.changed");
}
</script>

<template>
  <TicketActions
    :ticket="ticket"
    :quiet="Boolean(mine && may)"
    @saved="emit('saved', $event)"
    @changed="emit('changed')"
    @blocked="block"
  >
    <SaveButton
      v-if="mine && may"
      primary
      @click="open('end', mine)"
    >
      {{ t("session.end.title") }}
    </SaveButton>
    <SaveButton
      v-else-if="working && mayStart"
      @click="open('start')"
    >
      {{ t(past.length ? "session.again" : "session.startButton") }}
    </SaveButton>
  </TicketActions>

  <div
    v-for="one in running"
    :key="one.id"
    class="card flex flex-wrap items-center gap-4 border border-accent p-4"
    data-testid="session-running"
  >
    <span
      aria-hidden="true"
      class="size-2.5 rounded-full bg-danger"
    />
    <div class="min-w-0 grow">
      <p class="text-xs text-ink-muted">
        {{ t("session.running", { name: one.engineer ?? t("ticketLife.someone") }) }}
      </p>
      <p class="text-xl font-semibold text-ink-strong tabular-nums">
        {{ running_for(one) }}
      </p>
    </div>
    <template v-if="may">
      <button
        type="button"
        class="btn btn-quiet"
        @click="open('times', one)"
      >
        {{ t("session.times.title") }}
      </button>
      <button
        v-if="!one.mine"
        type="button"
        class="btn btn-outline"
        @click="open('end', one)"
      >
        {{ t("session.end.title") }}
      </button>
    </template>
  </div>

  <div
    v-if="after"
    class="rounded-xl border border-success bg-success-soft p-4 text-success"
    role="status"
    data-testid="session-saved"
  >
    <p class="font-semibold">
      {{ t("session.saved") }}
    </p>
    <p class="text-md">
      {{ after }}
    </p>
  </div>

  <details
    v-if="past.length || mayType"
    class="card p-4"
    data-testid="session-list"
  >
    <summary class="cursor-pointer font-semibold text-ink-strong">
      {{ t("session.list", { total: spent(sessions?.total_seconds ?? 0) }) }}
    </summary>
    <ul class="mt-2 flex flex-col divide-y divide-fv-line">
      <li
        v-for="one in past"
        :key="one.id"
        class="flex flex-wrap items-center gap-x-4 gap-y-1 py-2"
      >
        <div class="min-w-0 grow">
          <p class="text-ink-strong">
            {{ spent((new Date(one.ended_at!).getTime() - new Date(one.started_at).getTime()) / 1000) }}
            · {{ one.engineer ?? t("ticketLife.someone") }}
            · {{ t(`session.tools.${one.tool}` as TextKey) }}
          </p>
          <p class="text-sm text-ink-muted">
            {{ moment(one.started_at) }}<template v-if="one.contact">
              · <bdi>{{ one.contact }}</bdi>
            </template>
          </p>
          <p class="text-md wrap-anywhere">
            <bdi>{{ one.summary }}</bdi>
          </p>
        </div>
        <button
          v-if="may"
          type="button"
          class="btn btn-quiet"
          @click="open('times', one)"
        >
          {{ t("session.times.title") }}
        </button>
      </li>
    </ul>
    <button
      v-if="mayType"
      type="button"
      class="btn btn-outline mt-2"
      @click="open('past')"
    >
      {{ t("session.past.title") }}
    </button>
  </details>

  <template v-if="may">
    <SessionDialog
      ref="dialog"
      :ticket="ticket"
      :sessions="sessions"
      @saved="saved"
      @closed="dialogClosed"
    />
    <BeforeCloseDialog
      ref="before"
      :ticket="ticket"
      :sessions="sessions"
      :problem="problem"
      :save="t(blocked?.step === 'close' ? 'ticketLife.close.save' : 'ticketLife.resolve.save')"
      @version="recordVersion"
      @again="again"
    />
  </template>
</template>
