<script setup lang="ts">
// The team discussion: comments the client never sees, newest first, with "@name" for a colleague.
import { computed, nextTick, ref, useId } from "vue";

import ClientInitials from "@/clients/ClientInitials.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moment } from "../ticket";
import EntryText from "./EntryText.vue";
import FileLine from "./FileLine.vue";
import type { Place, ThreadFile } from "./files";
import { mentionedIn, typing, type Draft, type Entry, type Person } from "./thread";

const emit = defineEmits<{ attach: [place: Place]; purge: [file: ThreadFile] }>();
const props = defineProps<{ ticketId: string; entries: Entry[]; people: Person[]; add: (draft: Draft) => Promise<boolean>; busy: boolean }>();
const session = useSession();
const mayWrite = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const uid = useId();

const text = ref("");
const box = ref<HTMLTextAreaElement | null>(null);
const picked = new Set<string>();
const at = ref<{ from: number; query: string } | null>(null);
const active = ref(0);
const found = computed(() => {
  const query = at.value?.query.toLocaleLowerCase();
  return query === undefined ? [] : props.people.filter((p) => p.name.toLocaleLowerCase().includes(query));
});

function look(): void {
  const next = box.value ? typing(box.value.value, box.value.selectionStart) : null;
  if (next?.query !== at.value?.query) active.value = 0;
  at.value = next;
}

async function put(value: string, caret: number): Promise<void> {
  text.value = value;
  await nextTick();
  box.value?.focus();
  box.value?.setSelectionRange(caret, caret);
  look();
}

async function choose(person: Person): Promise<void> {
  if (!at.value || !box.value) return;
  const before = `${text.value.slice(0, at.value.from)}@${person.name} `;
  const after = text.value.slice(box.value.selectionStart);
  picked.add(person.id);
  await put(before + after, before.length);
  at.value = null;
}

/** The "Mention" button: types the "@" for you. */
function mention(): void {
  const caret = box.value?.selectionStart ?? text.value.length;
  const before = text.value.slice(0, caret);
  const sign = !before || /\s$/.test(before) ? "@" : " @";
  void put(before + sign + text.value.slice(caret), caret + sign.length);
}

async function post(): Promise<void> {
  if (!text.value.trim() || props.busy || session.savesBlocked) return;
  const saved = await props.add({ channel: "team", text: text.value,
    mentions: mentionedIn(text.value, props.people, picked) });
  if (!saved) return;
  text.value = "";
  picked.clear();
  at.value = null;
}

function onKey(event: KeyboardEvent): void {
  if (event.isComposing) return;
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    void post();
    return;
  }
  if (!found.value.length) return;
  if (event.key === "ArrowDown") active.value = (active.value + 1) % found.value.length;
  else if (event.key === "ArrowUp") active.value = (active.value + found.value.length - 1) % found.value.length;
  else if (event.key === "Enter" || event.key === "Tab") void choose(found.value[active.value]!);
  else if (event.key === "Escape") at.value = null;
  else return;
  event.preventDefault();
  event.stopPropagation();
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-3">
    <div
      v-if="mayWrite"
      class="flex flex-col gap-2 rounded-xl border border-dashed border-warning bg-warning-soft p-3"
      data-testid="team-composer"
    >
      <!-- On the surface colour, so the focus outline stays visible on the tinted box. -->
      <div class="flex rounded-xl bg-surface p-1">
        <textarea
          ref="box"
          v-model="text"
          class="field"
          dir="auto"
          rows="3"
          maxlength="10000"
          :aria-label="t('thread.teamLabel')"
          :placeholder="t('thread.teamHint')"
          aria-autocomplete="list"
          :aria-controls="found.length ? `${uid}-people` : undefined"
          :aria-activedescendant="found.length ? `${uid}-person-${active}` : undefined"
          @input="look"
          @click="look"
          @keydown="onKey"
          @blur="at = null"
        />
      </div>
      <ul
        v-if="found.length"
        :id="`${uid}-people`"
        role="listbox"
        :aria-label="t('thread.colleagues')"
        class="max-h-56 w-full max-w-72 overflow-y-auto rounded-xl border border-fv-line bg-surface p-1 shadow-card"
        @pointerdown.prevent
      >
        <li
          v-for="(person, i) in found"
          :id="`${uid}-person-${i}`"
          :key="person.id"
          role="option"
          :aria-selected="i === active"
          :class="['flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 max-md:min-h-11',
                   i === active && 'bg-brand-wash']"
          @pointermove="active = i"
          @click="choose(person)"
        >
          <ClientInitials
            :id="person.id"
            :name="person.name"
          />
          <bdi class="min-w-0 text-md font-semibold text-ink-strong wrap-anywhere">{{ person.name }}</bdi>
        </li>
      </ul>
      <div class="flex flex-wrap items-center gap-2">
        <button
          type="button"
          class="btn btn-outline"
          @click="mention"
        >
          {{ t("thread.mention") }}
        </button>
        <button
          type="button"
          class="btn btn-outline"
          @click="emit('attach', { channel: 'team' })"
        >
          <AppIcon name="attach" />
          {{ t("files.attachButton") }}
        </button>
        <p class="min-w-0 grow basis-48 text-xs font-semibold text-warning">
          {{ t("thread.teamOnly") }}
        </p>
        <SaveButton
          primary
          :disabled="busy || !text.trim()"
          @click="post"
        >
          {{ t("thread.post") }}
        </SaveButton>
      </div>
    </div>

    <p
      v-if="!entries.length"
      class="px-1 text-sm text-ink-muted"
    >
      {{ t("thread.teamEmpty") }}
    </p>
    <ol
      v-else
      class="flex flex-col gap-2"
      :aria-label="t('thread.teamFeed')"
      data-testid="team-feed"
    >
      <li
        v-for="entry in entries"
        :key="entry.id"
        :class="['flex gap-3 rounded-xl border bg-surface p-3',
                 entry.mentions_me ? 'border-l-4 border-warning' : 'border-fv-line']"
      >
        <ClientInitials
          :id="entry.author ?? entry.id"
          :name="entry.author ?? '?'"
        />
        <div class="min-w-0 grow">
          <p class="flex flex-wrap items-baseline gap-x-2 text-sm">
            <bdi class="font-semibold text-ink-strong">{{ entry.author ?? t("ticket.someone") }}</bdi>
            <time
              class="ml-auto text-xs text-ink-muted"
              :datetime="entry.at"
            >{{ moment(entry.at) }}</time>
          </p>
          <FileLine
            v-if="entry.file"
            :file="entry.file"
            :ticket-id="ticketId"
            :author="entry.author"
            @purge="emit('purge', $event)"
          />
          <EntryText
            v-else
            :text="entry.text"
            :names="entry.mentions.map((m) => m.name)"
          />
        </div>
      </li>
    </ol>
  </div>
</template>
