<script setup lang="ts">
// The client conversation: what we sent and what they said, newest first. Nothing from the team discussion is here.
import { computed, ref } from "vue";

import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moment, shown, type TicketPage } from "../ticket";
import EntryText from "./EntryText.vue";
import FileLine from "./FileLine.vue";
import type { Place, ThreadFile } from "./files";
import type { Draft, Entry, How } from "./thread";

const props = defineProps<{
  ticket: TicketPage;
  /** Where the ticket stands now, as the thread last said. */
  status: string;
  entries: Entry[];
  add: (draft: Draft) => Promise<boolean>;
  busy: boolean;
}>();
const emit = defineEmits<{ attach: [place: Place]; purge: [file: ThreadFile] }>();
const session = useSession();
const mayWrite = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);

const mode = ref<"reply" | "log">("reply");
const reply = ref("");
const said = ref("");
const how = ref<string>("phone");
const when = ref("");
let offered = ""; // the time filled in: left as it is, the backend takes "now"
const copied = ref<"" | "yes" | "failed">("");
const contact = computed(() => props.ticket.contact?.name ?? t("thread.theClient"));
const hows = (["phone", "email", "chat"] as const).map((value) => ({ value, label: t(`thread.how.${value}`) }));
/** YYYY-MM-DDTHH:mm in the reader's time, as a date and time field wants it. */
const local = (at: Date) => at.toLocaleString("sv-SE").slice(0, 16).replace(" ", "T");

function write(next: "reply" | "log"): void {
  mode.value = next;
  if (next === "log" && when.value === offered) when.value = offered = local(new Date());
}

async function copy(): Promise<void> {
  try {
    // A clipboard has no subject: the number leads the first line.
    await navigator.clipboard.writeText(`[${props.ticket.number}] ${props.ticket.title}\n\n${reply.value.trim()}`);
    copied.value = "yes";
  } catch {
    copied.value = "failed";
  }
}

async function sent(): Promise<void> {
  if (!await props.add({ channel: "client", direction: "out", text: reply.value })) return;
  reply.value = "";
  copied.value = "";
}

async function log(): Promise<void> {
  const at = when.value && when.value !== offered ? new Date(when.value) : null;
  const saved = await props.add({ channel: "client", direction: "in", text: said.value, how: how.value as How,
    said_at: at && !Number.isNaN(at.getTime()) ? at.toISOString() : null });
  if (!saved) return;
  said.value = "";
  when.value = offered = "";
  mode.value = "reply";
}

const MODES = ["reply", "log"] as const;
</script>

<template>
  <div class="flex min-w-0 flex-col gap-3">
    <p
      v-if="mayWrite && status === 'closed'"
      class="card p-3 text-sm text-text"
      data-testid="thread-closed"
    >
      {{ t("thread.closed") }}
    </p>
    <div
      v-else-if="mayWrite"
      class="flex flex-col gap-2 rounded-xl border border-accent bg-surface p-3"
      data-testid="client-composer"
    >
      <div
        role="group"
        class="flex flex-wrap gap-1"
        :aria-label="t('thread.what')"
      >
        <button
          v-for="one in MODES"
          :key="one"
          type="button"
          :class="['btn', mode === one ? 'bg-brand-wash text-brand-ink' : 'btn-outline']"
          :aria-pressed="mode === one"
          @click="write(one)"
        >
          {{ t(`thread.modes.${one}`) }}
        </button>
      </div>

      <template v-if="mode === 'reply'">
        <textarea
          v-model="reply"
          class="field"
          dir="auto"
          rows="3"
          maxlength="10000"
          :aria-label="t('thread.modes.reply')"
          :placeholder="t('thread.writeTo', { name: contact })"
          @input="copied = ''"
        />
        <div
          v-if="copied === 'yes'"
          role="status"
          class="rounded-lg bg-success-soft p-3 text-success"
          data-testid="reply-copied"
        >
          <p class="text-md font-semibold">
            {{ t("thread.copied", { number: ticket.number }) }}
          </p>
          <p class="text-sm">
            {{ t("thread.copiedNext") }}
          </p>
        </div>
        <p
          v-if="copied === 'failed'"
          role="alert"
          class="text-sm text-danger"
        >
          {{ t("thread.copyFailed") }}
        </p>
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="btn btn-outline"
            @click="emit('attach', { channel: 'client', direction: 'out' })"
          >
            <AppIcon name="attach" />
            {{ t("files.attachButton") }}
          </button>
          <p class="min-w-0 grow basis-48 text-xs text-ink-muted">
            {{ t("thread.replyNote") }}
          </p>
          <button
            type="button"
            class="btn btn-fill"
            :disabled="!reply.trim()"
            @click="copy"
          >
            {{ t("thread.copy") }}
          </button>
          <SaveButton
            :disabled="busy || !reply.trim()"
            @click="sent"
          >
            {{ t("thread.markSent") }}
          </SaveButton>
        </div>
      </template>

      <template v-else>
        <div class="flex flex-wrap gap-3">
          <div class="min-w-40">
            <label
              for="thread-how"
              class="field-label"
            >{{ t("thread.howLabel") }}</label>
            <SelectField
              id="thread-how"
              v-model="how"
              :options="hows"
            />
          </div>
          <div>
            <label
              for="thread-when"
              class="field-label"
            >{{ t("thread.when") }}</label>
            <input
              id="thread-when"
              v-model="when"
              type="datetime-local"
              class="field"
              :max="local(new Date())"
            >
          </div>
        </div>
        <textarea
          v-model="said"
          class="field"
          dir="auto"
          rows="3"
          maxlength="10000"
          :aria-label="t('thread.saidLabel')"
          :placeholder="t('thread.saidHint', { name: contact })"
        />
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="btn btn-outline"
            @click="emit('attach', { channel: 'client', direction: 'in' })"
          >
            <AppIcon name="attach" />
            {{ t("files.attachButton") }}
          </button>
          <p class="min-w-0 grow basis-48 text-xs text-ink-muted">
            {{ t("thread.logNote") }}
          </p>
          <SaveButton
            primary
            :disabled="busy || !said.trim()"
            @click="log"
          >
            {{ t("thread.save") }}
          </SaveButton>
        </div>
      </template>
    </div>

    <ol
      class="flex flex-col gap-2"
      :aria-label="t('thread.clientFeed')"
      data-testid="client-feed"
    >
      <li
        v-for="entry in entries"
        :key="entry.id"
        :class="['rounded-xl border bg-surface p-3',
                 entry.direction === 'out' ? 'ml-6 border-accent md:ml-12' : 'mr-6 border-fv-line md:mr-12']"
      >
        <p class="mb-1 flex flex-wrap items-baseline gap-x-2 text-sm">
          <bdi
            v-if="entry.file?.state === 'deleted'"
            class="font-semibold text-ink-strong"
          >{{ entry.author ?? t("ticket.someone") }}</bdi>
          <span
            v-if="entry.file?.state !== 'deleted'"
            :class="['font-semibold', entry.direction === 'out' ? 'text-accent-text' : 'text-ink-strong']"
          >
            <!-- A file added with a reply was not sent from here. -->
            {{ t(entry.direction === "in" ? "thread.fromClient" : entry.file ? "files.forClient" : "thread.sentToClient") }}
          </span>
          <bdi
            v-if="entry.file?.state !== 'deleted'"
            class="font-semibold text-ink-strong"
          >
            {{ entry.direction === "out" ? entry.author ?? t("ticket.someone") : contact }}
          </bdi>
          <span
            v-if="entry.how"
            class="text-text"
          >{{ t(`thread.how.${entry.how}`).toLowerCase() }}</span>
          <time
            class="ml-auto text-xs text-ink-muted"
            :datetime="entry.at"
          >{{ moment(entry.at) }}</time>
        </p>
        <FileLine
          v-if="entry.file"
          :file="entry.file"
          :ticket-id="ticket.id"
          :author="entry.author"
          @purge="emit('purge', $event)"
        />
        <EntryText
          v-else
          :text="entry.text"
        />
      </li>
      <li
        v-if="ticket.description"
        class="mr-6 rounded-xl border border-fv-line bg-surface p-3 md:mr-12"
      >
        <p class="mb-1 flex flex-wrap items-baseline gap-x-2 text-sm font-semibold text-ink-strong">
          <template v-if="ticket.came_by === 'internal'">
            {{ t("ticket.happened") }}
          </template>
          <template v-else>
            <span>{{ t("thread.fromClient") }}</span>
            <bdi>{{ contact }}</bdi>
          </template>
          <time
            class="ml-auto text-xs font-normal text-ink-muted"
            :datetime="ticket.first_contact_at"
          >{{ moment(ticket.first_contact_at) }}</time>
        </p>
        <p
          class="text-base whitespace-pre-wrap text-ink-strong wrap-anywhere"
          dir="auto"
          data-testid="ticket-description"
          v-text="ticket.description"
        />
      </li>
      <li class="flex flex-wrap justify-between gap-2 px-1 text-sm text-text">
        <span>{{ t("ticket.openedLine", { name: ticket.created_by ?? t("ticket.someone"),
                                          cover: shown(ticket.cover).label.toLowerCase() }) }}</span>
        <time :datetime="ticket.created_at">{{ moment(ticket.created_at) }}</time>
      </li>
    </ol>
  </div>
</template>
