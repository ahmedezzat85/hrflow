<script setup lang="ts">
// "Edit details" of a client. When someone else saved first, nothing is stored: the window shows who it was and what
// they saved, keeps what this person typed, and "Save again" saves on top of the new version (D-086).
import { computed, nextTick, onBeforeUnmount, ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { outcome, type SavedByOther } from "./change";
import type { ClientPage } from "./client";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage] }>();

type Field = "name" | "name_ar" | "legal_name" | "tax_number" | "address" | "city" | "phone" | "note";
// `max`: as long as the column (ClientDetails in be/app/clients/routes.py).
const GROUPS: { title: TextKey | null; fields: { key: Field; label: TextKey; max: number; wide?: boolean }[] }[] = [
  { title: "client.nameGroup", fields: [
    { key: "name", label: "client.name", max: 255 },
    { key: "name_ar", label: "client.nameAr", max: 255 },
    { key: "legal_name", label: "client.legalName", max: 255 },
    { key: "tax_number", label: "client.taxNumber", max: 50 },
  ] },
  { title: "client.reachGroup", fields: [
    { key: "address", label: "client.address", max: 500, wide: true },
    { key: "city", label: "client.city", max: 100 },
    { key: "phone", label: "client.phone", max: 50 },
  ] },
  { title: null, fields: [{ key: "note", label: "client.staffNote", max: 2000, wide: true }] },
];

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const form = ref<Record<Field, string>>(detailsOf(props.client));
const busy = ref(false);
const problem = ref("");
const other = ref<SavedByOther | null>(null); // who saved first
const valuesBy = ref<string | null>(null); // whose values the page now holds, when that is certain
const changed = ref<Field[]>([]); // the fields they changed
const stopped = ref(false); // archived or gone meanwhile: saving again cannot work
let turn = 0; // an answer that arrives after the window was closed belongs to an earlier one
onBeforeUnmount(() => (turn += 1));

const stored = computed(() => detailsOf(props.client));

function detailsOf(client: ClientPage): Record<Field, string> {
  const { name, name_ar, legal_name, tax_number, address, city, phone, note } = client;
  return { name, name_ar: name_ar ?? "", legal_name: legal_name ?? "", tax_number: tax_number ?? "",
    address: address ?? "", city: city ?? "", phone: phone ?? "", note: note ?? "" };
}

function forget(): void {
  problem.value = "";
  other.value = null;
  valuesBy.value = null;
  changed.value = [];
}

async function open(): Promise<void> {
  turn += 1;
  form.value = detailsOf(props.client);
  busy.value = stopped.value = false;
  forget();
  await dialog.value?.open();
  await nextTick();
  document.getElementById(`${id}-name`)?.focus();
}

/** Someone else saved first: reads the client again and keeps what this person changed. */
async function readAgain(first: SavedByOther, mine: number): Promise<void> {
  const now = await outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: props.client.id } } }));
  if (mine !== turn) return;
  if (!("client" in now)) {
    problem.value = "problem" in now ? now.problem : t("client.failed");
    return;
  }
  const kept = keepMine(stored.value, detailsOf(now.client), form.value);
  form.value = kept.form;
  if (now.client.archived_at) {
    stopped.value = true;
    problem.value = t("client.archivedMeanwhile");
  } else {
    changed.value = kept.changed;
    other.value = first;
    valuesBy.value = savedValuesBy(first, props.client.version, now.client.version);
  }
  emit("changed", now.client);
}

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  const mine = turn;
  busy.value = true;
  const done = await outcome(api.PUT("/api/clients/{client_id}", {
    params: { path: { client_id: props.client.id } },
    body: { ...form.value, version: props.client.version },
  }));
  if ("client" in done) emit("changed", done.client);
  if (mine !== turn) return;
  if ("client" in done) dialog.value?.close();
  else {
    forget();
    await nextTick(); // the banner is made again, so it is read out and takes the focus again
    if ("other" in done) await readAgain(done.other, mine);
    else problem.value = done.problem;
  }
  if (mine === turn) busy.value = false;
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('client.edit')"
    :text="t('client.editText')"
    @closed="turn += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="client-edit"
      @submit.prevent="save"
    >
      <ChangedByOther
        v-if="other"
        class="mb-5"
        :saved="other"
        :marked="changed.length > 0"
      />
      <NotSaved
        v-if="problem"
        class="mb-5"
        :title="t('client.notSaved')"
        :text="problem"
      />
      <fieldset
        v-for="(group, g) in GROUPS"
        :key="g"
        :disabled="busy"
        class="mb-5 grid min-w-0 gap-4 last:mb-0 sm:grid-cols-2"
      >
        <legend
          v-if="group.title"
          class="mb-2 font-semibold text-ink-strong"
        >
          {{ t(group.title) }}
        </legend>
        <div
          v-for="field in group.fields"
          :key="field.key"
          :class="['min-w-0', field.wide ? 'sm:col-span-2' : '']"
        >
          <label
            :for="`${id}-${field.key}`"
            class="mb-1 block text-sm font-semibold text-ink-label"
          >
            {{ t(field.label) }}
            <span class="ml-1 text-xs font-normal text-ink-muted">{{
              t(field.key === "name" ? "client.required" : "client.optional")
            }}</span>
          </label>
          <component
            :is="field.key === 'note' ? 'textarea' : 'input'"
            :id="`${id}-${field.key}`"
            :value="form[field.key]"
            :name="field.key"
            :type="field.key === 'note' ? undefined : 'text'"
            :rows="field.key === 'note' ? 3 : undefined"
            :maxlength="field.max"
            :required="field.key === 'name'"
            :aria-describedby="`${id}-${field.key}-saved ${id}-${field.key}-hint`"
            dir="auto"
            autocomplete="off"
            class="block w-full rounded-lg border border-field-outline bg-surface px-3 py-2 text-text focus-visible:outline-2 focus-visible:outline-accent"
            @input="form[field.key] = ($event.target as HTMLInputElement).value"
          />
          <SavedValue
            v-if="changed.includes(field.key)"
            :id="`${id}-${field.key}-saved`"
            :by="valuesBy"
            :value="stored[field.key]"
          />
          <p
            v-if="field.key === 'note'"
            :id="`${id}-note-hint`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("client.noPatients") }}
          </p>
        </div>
      </fieldset>
    </form>
    <template #buttons>
      <button
        type="button"
        class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="dialog?.close()"
      >
        {{ other ? t("conflict.discard") : t("client.cancel") }}
      </button>
      <SaveButton
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || stopped"
      >
        {{ other ? t("conflict.saveAgain") : t("client.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
