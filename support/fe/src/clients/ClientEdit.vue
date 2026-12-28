<script setup lang="ts">
// "Edit details" of a client. When someone else saved first, nothing is stored: the window shows who it was and what
// they saved, keeps what this person typed, and "Save again" saves on top of the new version (D-086).
import { nextTick, ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import { useSaving } from "./saving";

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
const path = (client: ClientPage) => ({ params: { path: { client_id: client.id } } });
const { form, stored, busy, problem, other, valuesBy, changed, stopped, start, leave, save } = useSaving(props.client, {
  fieldsOf: detailsOf,
  versionOf: (client) => client.version,
  send: (typed, from) => outcome(api.PUT("/api/clients/{client_id}", { ...path(from), body: { ...typed, version: from.version } })),
  read: (from) => outcome(api.GET("/api/clients/{client_id}", path(from))),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("client.archivedMeanwhile") : ""),
});

function detailsOf(client: ClientPage): Record<Field, string> {
  const { name, name_ar, legal_name, tax_number, address, city, phone, note } = client;
  return { name, name_ar: name_ar ?? "", legal_name: legal_name ?? "", tax_number: tax_number ?? "",
    address: address ?? "", city: city ?? "", phone: phone ?? "", note: note ?? "" };
}

async function open(): Promise<void> {
  start(props.client);
  await dialog.value?.open();
  await nextTick();
  document.getElementById(`${id}-name`)?.focus();
}

async function submit(): Promise<void> {
  if (!busy.value && !stopped.value && await save(true)) dialog.value?.close();
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('client.edit')"
    :text="t('client.editText')"
    @closed="leave"
  >
    <form
      :id="`${id}-form`"
      data-testid="client-edit"
      @submit.prevent="submit"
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
