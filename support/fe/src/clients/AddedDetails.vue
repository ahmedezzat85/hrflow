<script setup lang="ts">
// The optional phone and contact name of a client that was just added in a form (D-085). They are saved by themselves, in
// one call, when the focus leaves both fields or on Enter; the focus is never taken from what the person does next. The
// form around it calls `finish` before it goes on: false means that something typed here is not saved.
import { computed, nextTick, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { outcome, type SavedByOther } from "./change";
import type { ClientPage } from "./client";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage] }>();

const FIELDS = [
  { key: "phone", label: "client.phone", max: 50 },
  { key: "contact_name", label: "clientSearch.contactName", max: 255 },
] as const;
type Field = (typeof FIELDS)[number]["key"];
type Form = Record<Field, string>;

const id = useId();
const contactId = crypto.randomUUID();
const root = ref<HTMLElement | null>(null);
const saved = ref(props.client); // as last read; the parent hands a new one back only later
const form = ref<Form>(fieldsOf(props.client));
const state = ref<"idle" | "saving" | "saved">("idle");
const problem = ref("");
const other = ref<SavedByOther | null>(null); // who saved first
const valuesBy = ref<string | null>(null); // whose values those are, when that is certain
const changed = ref<Field[]>([]); // the fields they changed
const stored = computed(() => fieldsOf(saved.value));

function contactOf(client: ClientPage) {
  return client.contacts.find((c) => c.id === contactId);
}
function fieldsOf(client: ClientPage): Form {
  return { phone: client.phone ?? "", contact_name: contactOf(client)?.name ?? "" };
}
function trimmed(typed: Form): Form {
  return { phone: typed.phone.trim(), contact_name: typed.contact_name.trim() };
}
const same = (a: Form, b: Form) => FIELDS.every(({ key }) => a[key] === b[key]);

function take(client: ClientPage): void {
  saved.value = client;
  emit("changed", client);
}

function forget(): void {
  problem.value = "";
  other.value = null;
  valuesBy.value = null;
  changed.value = [];
}

async function send(asked: boolean): Promise<boolean> {
  if (other.value && !asked) return false; // "Save again" is the person's decision
  const typed = { ...form.value };
  const mine = trimmed(typed);
  if (same(mine, stored.value)) {
    forget();
    return true;
  }
  state.value = "saving";
  const params = { path: { client_id: saved.value.id } };
  const done = await outcome(api.PUT("/api/clients/{client_id}/first-contact", { params, body: {
    ...mine, version: saved.value.version, contact_id: contactId, contact_version: contactOf(saved.value)?.version ?? 0 } }));
  const now = "other" in done ? await outcome(api.GET("/api/clients/{client_id}", { params })) : done;
  state.value = "idle";
  forget();
  if (!("client" in now)) {
    problem.value = "problem" in now ? now.problem : t("client.failed");
    return false;
  }
  // Refused, but it holds what was typed: the first try was saved and only its answer was lost.
  if ("other" in done && !same(mine, fieldsOf(now.client))) {
    const kept = keepMine(stored.value, fieldsOf(now.client), form.value);
    form.value = kept.form;
    valuesBy.value = savedValuesBy(done.other, saved.value.version, now.client.version);
    take(now.client);
    if (now.client.archived_at) problem.value = t("clientSearch.archivedMeanwhile");
    else {
      changed.value = kept.changed;
      other.value = done.other;
    }
    return false;
  }
  if (same(form.value, typed)) form.value = fieldsOf(now.client); // otherwise the person has typed on
  take(now.client);
  state.value = "saved";
  return true;
}

// One after the other: each save needs the version that the one before it made.
let last: Promise<boolean> = Promise.resolve(true);
function save(asked: boolean): Promise<boolean> {
  last = last.then(() => send(asked));
  return last;
}

function left(event: FocusEvent): void {
  if (!root.value?.contains(event.relatedTarget as Node | null)) void save(false);
}

/** The pressed button goes away with the message, so the focus goes to the first field. */
async function answerMessage(saveAgain: boolean): Promise<void> {
  if (saveAgain) await save(true);
  else {
    form.value = { ...stored.value };
    forget();
  }
  await nextTick();
  if (document.activeElement === document.body) document.getElementById(`${id}-phone`)?.focus();
}

defineExpose({ finish: () => save(false) });
</script>

<template>
  <div
    ref="root"
    data-testid="added-details"
    @focusout="left"
  >
    <div class="grid gap-4 sm:grid-cols-2">
      <div
        v-for="field in FIELDS"
        :key="field.key"
        class="min-w-0"
      >
        <label
          :for="`${id}-${field.key}`"
          class="mb-1 block text-sm font-semibold text-ink-label"
        >
          {{ t(field.label) }}
          <span class="ml-1 text-xs font-normal text-ink-muted">{{ t("client.optional") }}</span>
        </label>
        <input
          :id="`${id}-${field.key}`"
          v-model="form[field.key]"
          :name="field.key"
          type="text"
          :inputmode="field.key === 'phone' ? 'tel' : undefined"
          :maxlength="field.max"
          :aria-describedby="changed.includes(field.key) ? `${id}-${field.key}-saved` : undefined"
          dir="auto"
          autocomplete="off"
          class="block w-full rounded-lg border border-field-outline bg-surface px-3 py-2 text-text focus-visible:outline-2 focus-visible:outline-accent"
          @input="state = 'idle'"
          @keydown.enter.prevent="$event.isComposing || save(true)"
        >
        <SavedValue
          v-if="changed.includes(field.key)"
          :id="`${id}-${field.key}-saved`"
          :by="valuesBy"
          :value="stored[field.key]"
        />
      </div>
    </div>
    <ChangedByOther
      v-if="other"
      stay
      class="mt-3"
      :saved="other"
      :marked="changed.length > 0"
    />
    <NotSaved
      v-if="problem"
      stay
      class="mt-3"
      :title="t('client.notSaved')"
      :text="problem"
    />
    <div
      v-if="other || problem"
      class="mt-3 flex flex-wrap justify-end gap-2"
    >
      <button
        v-if="other"
        type="button"
        class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="answerMessage(false)"
      >
        {{ t("conflict.discard") }}
      </button>
      <SaveButton @click="answerMessage(true)">
        {{ t(other ? "conflict.saveAgain" : "states.retry") }}
      </SaveButton>
    </div>
    <p
      role="status"
      class="mt-1 text-sm text-ink-muted"
    >
      {{ state === "saving" ? t("clientSearch.saving") : state === "saved" ? t("clientSearch.saved") : "" }}
    </p>
  </div>
</template>
