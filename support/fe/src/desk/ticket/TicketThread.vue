<script setup lang="ts">
// The discussion of a ticket (TKT-5): the client conversation and the team discussion, in two tabs that look apart.
import { computed, onBeforeUnmount, ref, watch } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientConversation from "./thread/ClientConversation.vue";
import TeamDiscussion from "./thread/TeamDiscussion.vue";
import type { Draft, Thread } from "./thread/thread";
import type { TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage }>();
/** The ticket itself may have changed (a reply reopened it): read it again. */
const emit = defineEmits<{ changed: [] }>();

const thread = ref<Thread | null>(null);
const failed = ref(false);
const tab = ref<"client" | "team">("client");
const busy = ref(false);
const problem = ref("");
const offerOpen = ref(false); // a reply was logged on a waiting ticket
let asked: AbortController | null = null;
let entryId = crypto.randomUUID(); // one for each entry: a second try adds nothing twice

async function load(): Promise<void> {
  asked?.abort();
  const mine = (asked = new AbortController());
  failed.value = false;
  try {
    const { data } = await api.GET("/api/desk/tickets/{ticket_id}/thread", {
      params: { path: { ticket_id: props.ticket.id } }, signal: mine.signal });
    if (asked !== mine) return;
    if (data) thread.value = data;
    else failed.value = true;
  } catch {
    if (asked === mine) failed.value = true;
  }
}
watch(() => props.ticket.id, () => {
  thread.value = null;
  tab.value = "client";
  problem.value = "";
  offerOpen.value = false;
});
watch(() => [props.ticket.id, props.ticket.version], () => void load(), { immediate: true });
onBeforeUnmount(() => asked?.abort());

const REFUSED: Record<string, TextKey> = {
  "ticket is closed": "thread.closed",
  "client is archived": "thread.archived",
  "cannot be mentioned": "thread.notMentionable",
  "said later than now": "thread.later",
  "said too long ago": "thread.tooOld",
  "already added": "thread.alreadySaved",
};

async function add(draft: Draft): Promise<boolean> {
  if (busy.value) return false;
  busy.value = true;
  problem.value = "";
  const ticket = props.ticket;
  try {
    const { data, error } = await api.POST("/api/desk/tickets/{ticket_id}/messages", {
      params: { path: { ticket_id: ticket.id } }, body: { mentions: [], ...draft, id: entryId } });
    if (ticket.id !== props.ticket.id) return false;
    if (data) {
      asked?.abort(); // an older read must not replace this answer
      asked = null;
      thread.value = data;
      entryId = crypto.randomUUID();
      if (draft.direction === "in") offerOpen.value = data.status === "waiting";
      if (draft.direction === "in" || data.status !== ticket.status) emit("changed");
      return true;
    }
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    problem.value = t(REFUSED[detail] ?? "thread.failed");
    if (detail === "already added") entryId = crypto.randomUUID();
    // What refused it may have changed since the page was read.
    if (REFUSED[detail]) {
      void load();
      emit("changed");
    }
  } catch {
    problem.value = t("thread.failed");
  } finally {
    busy.value = false;
  }
  return false;
}

// TKT-4's "steps" route. It is not in this branch's API types yet: type this call once both are merged.
type Step = (path: string, init: object) => Promise<{ response: Response }>;

async function setOpen(): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  problem.value = "";
  const params = { path: { ticket_id: props.ticket.id } };
  try {
    const { data } = await api.GET("/api/desk/tickets/{ticket_id}", { params });
    const done = data && await (api.POST as unknown as Step)("/api/desk/tickets/{ticket_id}/steps", {
      params, body: { step: "open", version: data.version } });
    if (done?.response.ok) offerOpen.value = false;
    else problem.value = t("thread.notOpened");
    await load();
    emit("changed");
  } catch {
    problem.value = t("thread.notOpened");
  } finally {
    busy.value = false;
  }
}

/** The newest team comment that names the reader. The client tab only points to it: its words stay with the team. */
const mentionedBy = computed(() => thread.value?.team.find((entry) => entry.mentions_me));
const TABS = ["client", "team"] as const;

function onTabKey(event: KeyboardEvent): void {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  tab.value = tab.value === "client" ? "team" : "client";
  document.getElementById(`thread-tab-${tab.value}`)?.focus();
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-3">
    <div
      role="tablist"
      class="flex gap-4 border-b border-fv-line"
      :aria-label="t('thread.tabs')"
    >
      <button
        v-for="one in TABS"
        :id="`thread-tab-${one}`"
        :key="one"
        type="button"
        role="tab"
        :aria-selected="tab === one"
        :aria-controls="`thread-panel-${one}`"
        :tabindex="tab === one ? 0 : -1"
        :class="['-mb-px flex min-h-9 items-center gap-2 border-b-2 px-1 text-md font-semibold max-md:min-h-11',
                 tab !== one ? 'border-transparent text-text'
                 : one === 'client' ? 'border-accent text-accent-text' : 'border-warning text-warning']"
        @click="tab = one"
        @keydown="onTabKey"
      >
        {{ t(`thread.tab.${one}`) }}
        <span
          v-if="one === 'team' && thread?.team.length"
          class="pill bg-warning-soft text-warning"
        >{{ thread.team.length }}</span>
      </button>
    </div>

    <NotSaved
      v-if="problem"
      :key="problem"
      :title="t('thread.notSaved')"
      :text="problem"
    />
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <LoadingState v-else-if="!thread" />
    <template v-if="thread">
      <!-- Both stay in the page, so what is typed in one is kept while reading the other. -->
      <div
        v-show="tab === 'client'"
        id="thread-panel-client"
        role="tabpanel"
        aria-labelledby="thread-tab-client"
        class="flex min-w-0 flex-col gap-3"
      >
        <p
          v-if="mentionedBy"
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-warning bg-warning-soft px-3 py-2 text-sm text-ink-strong"
          data-testid="mentioned-you"
        >
          <span>{{ t("thread.mentionedYou", { name: mentionedBy.author ?? t("ticket.someone") }) }}</span>
          <button
            type="button"
            class="btn btn-outline"
            @click="tab = 'team'"
          >
            {{ t("thread.openTeam") }}
          </button>
        </p>
        <div
          v-if="offerOpen && thread.status === 'waiting'"
          class="card flex flex-wrap items-center justify-between gap-2 p-3 text-sm text-ink-strong"
          data-testid="offer-open"
        >
          <span>{{ t("thread.stillWaiting") }}</span>
          <SaveButton
            :disabled="busy"
            @click="setOpen"
          >
            {{ t("thread.setOpen") }}
          </SaveButton>
        </div>
        <ClientConversation
          :key="ticket.id"
          :ticket="ticket"
          :status="thread.status"
          :entries="thread.client"
          :add="add"
          :busy="busy"
        />
      </div>
      <div
        v-show="tab === 'team'"
        id="thread-panel-team"
        role="tabpanel"
        aria-labelledby="thread-tab-team"
      >
        <TeamDiscussion
          :key="ticket.id"
          :entries="thread.team"
          :people="thread.people"
          :add="add"
          :busy="busy"
        />
      </div>
    </template>
  </div>
</template>
