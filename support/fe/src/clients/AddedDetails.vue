<script setup lang="ts">
// The optional phone and contact name of a client that was just added in a form (D-085). They are saved by themselves, in
// one call, when the focus leaves both fields or on Enter; the focus is never taken from what the person does next. The
// form around it calls `finish` before it goes on: false means that something typed here is not saved.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import { useSaving } from "./saving";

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
const wasSaved = ref(false);
const session = useSession();
const contactOf = (client: ClientPage) => client.contacts.find((c) => c.id === contactId);
const path = (client: ClientPage) => ({ params: { path: { client_id: client.id } } });
const { form, stored, busy, problem, other, valuesBy, changed, stopped, dirty, forget, save } = useSaving(props.client, {
  fieldsOf: (client): Form => ({ phone: client.phone ?? "", contact_name: contactOf(client)?.name ?? "" }),
  // Both can be changed by someone else. One more means exactly one save.
  versionOf: (client) => client.version + (contactOf(client)?.version ?? 0),
  send: (typed, from) => outcome(api.PUT("/api/clients/{client_id}/first-contact", { ...path(from), body: {
    phone: typed.phone.trim(), contact_name: typed.contact_name.trim(), version: from.version, contact_id: contactId,
    contact_version: contactOf(from)?.version ?? 0 } })),
  read: (from) => outcome(api.GET("/api/clients/{client_id}", path(from))),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("clientSearch.archivedMeanwhile") : ""),
  onlyChanges: true,
});
const status = computed(() => {
  if (busy.value) return t("clientSearch.saving");
  return wasSaved.value && !dirty.value && !problem.value && !other.value ? t("clientSearch.saved") : "";
});

/** Saves what is typed, and what is typed while that is on its way. False: something typed is not stored, or someone archived
 *  the client. `again`: "Save again" was pressed for the conflict on the screen. */
async function store(again = false): Promise<boolean> {
  clearTimeout(later);
  do {
    const sends = dirty.value;
    if (!(await save(again))) return false;
    wasSaved.value ||= sends;
  } while (dirty.value);
  return true;
}

// Leaving with a press of the pointer: the save waits until the press is over. Its messages move what is below, and the
// pressed button would slip away from under the pointer before the click counts.
let pressed = false;
let waits = false;
let later = 0;
const down = () => (pressed = true);
function up(): void {
  pressed = false;
  if (waits) later = window.setTimeout(() => void store()); // after the click, unless that saves by itself
  waits = false;
}
onMounted(() => {
  window.addEventListener("pointerdown", down, true);
  for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, up, true);
});
onBeforeUnmount(() => {
  clearTimeout(later); // discarded: a save that waits is dropped too
  window.removeEventListener("pointerdown", down, true);
  for (const end of ["pointerup", "pointercancel"]) window.removeEventListener(end, up, true);
});

function left(event: FocusEvent): void {
  const to = event.relatedTarget as Element | null;
  if (root.value?.contains(to) || to?.closest("[data-discards]")) return; // on the way to "Change without saving"
  if (pressed) waits = true;
  else void store();
}

// What was typed while saving was off is saved when it is possible again.
watch(() => session.savesBlocked, (blocked) => {
  if (!blocked && dirty.value) void store();
});

/** The pressed button goes away with the message, so the focus goes to the first field. */
async function answerMessage(saveAgain: boolean): Promise<void> {
  if (saveAgain) await store(true);
  else {
    form.value = { ...stored.value };
    forget();
  }
  await nextTick();
  if (document.activeElement === document.body) document.getElementById(`${id}-phone`)?.focus();
}

const pending = computed(() => dirty.value || stopped.value || problem.value !== "" || other.value !== null);
defineExpose({ finish: () => store(), pending });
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
          @keydown.enter.prevent="$event.isComposing || store()"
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
      {{ status }}
    </p>
  </div>
</template>
