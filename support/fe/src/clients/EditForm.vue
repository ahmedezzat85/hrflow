<script setup lang="ts">
// The window of every form about a client: its details, a site or a contact. It shows the fields it is given and saves with
// useSaving, so the conflict, "Save again" and "Discard my changes" are the same everywhere.
import { computed, nextTick, ref, useId } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { ClientPage } from "./client";
import type { FieldGroup, FormField, Saved } from "./form";
import { useSaving, type SavingOptions, type Typed } from "./saving";

const props = defineProps<{
  client: ClientPage;
  title: string;
  text: string;
  saveText: string;
  name: string; // for the tests
  /** The fields, for the client the form is about now. */
  groups: (client: ClientPage) => FieldGroup[];
  saving: SavingOptions<Typed>;
}>();
const emit = defineEmits<{ saved: [saved: Saved] }>();

const CONTROL = "block w-full rounded-lg border border-field-outline bg-surface px-3 py-2 text-text focus-visible:outline-2 focus-visible:outline-accent";

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const { base, form, stored, busy, problem, other, valuesBy, changed, stopped, start, leave, save } = useSaving(props.client, props.saving);
const shown = computed(() => props.groups(base.value));
const marked = computed(() => shown.value.some((group) => group.fields.some((field) => changed.value.includes(field.key))));

function savedValue(field: FormField): string | undefined {
  const value = stored.value[field.key];
  if (field.kind === "check") return t(value ? "client.yes" : "client.no");
  return field.options?.find((option) => option.value === value)?.label ?? value;
}

async function open(): Promise<void> {
  start(props.client);
  await dialog.value?.open();
  await nextTick();
  document.getElementById(`${id}-name`)?.focus();
}

async function submit(): Promise<void> {
  if (busy.value || stopped.value) return;
  const name = form.value.name?.trim() ?? "";
  const replaced = changed.value.some((key) => form.value[key]?.trim() !== stored.value[key]) ? valuesBy.value : null;
  if (!await save(true)) return;
  dialog.value?.close();
  emit("saved", { name, replaced });
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="title"
    :text="text"
    @closed="leave"
  >
    <form
      :id="`${id}-form`"
      :data-testid="name"
      @submit.prevent="submit"
    >
      <ChangedByOther
        v-if="other"
        class="mb-5"
        :saved="other"
        :marked="marked"
      />
      <NotSaved
        v-if="problem"
        class="mb-5"
        :title="t('client.notSaved')"
        :text="problem"
      />
      <slot />
      <fieldset
        v-for="(group, g) in shown"
        :key="g"
        :disabled="busy"
        class="mb-5 grid min-w-0 gap-4 last:mb-0 sm:grid-cols-2"
      >
        <legend
          v-if="group.title"
          class="mb-2 font-semibold text-ink-strong"
        >
          {{ group.title }}
        </legend>
        <div
          v-for="field in group.fields"
          :key="field.key"
          :class="['min-w-0', field.wide ? 'sm:col-span-2' : '']"
        >
          <label
            v-if="field.kind === 'check'"
            class="flex items-center gap-2 font-semibold text-ink-strong"
          >
            <input
              :id="`${id}-${field.key}`"
              type="checkbox"
              :name="field.key"
              :checked="form[field.key] !== ''"
              :aria-describedby="`${id}-${field.key}-saved ${id}-${field.key}-hint`"
              class="size-4 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              @change="form[field.key] = ($event.target as HTMLInputElement).checked ? 'yes' : ''"
            >
            {{ field.label }}
          </label>
          <template v-else>
            <label
              :for="`${id}-${field.key}`"
              class="mb-1 block text-sm font-semibold text-ink-label"
            >
              {{ field.label }}
              <span class="ml-1 text-xs font-normal text-ink-muted">{{ t(field.required ? "client.required" : "client.optional") }}</span>
            </label>
            <select
              v-if="field.kind === 'select'"
              :id="`${id}-${field.key}`"
              v-model="form[field.key]"
              :name="field.key"
              :required="field.required"
              :aria-describedby="`${id}-${field.key}-saved ${id}-${field.key}-hint`"
              :class="CONTROL"
            >
              <option
                v-for="option in field.options"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </option>
            </select>
            <component
              :is="field.kind === 'area' ? 'textarea' : 'input'"
              v-else
              :id="`${id}-${field.key}`"
              :value="form[field.key]"
              :name="field.key"
              :type="field.kind === 'area' ? undefined : 'text'"
              :rows="field.kind === 'area' ? 3 : undefined"
              :maxlength="field.max"
              :required="field.required"
              :aria-describedby="`${id}-${field.key}-saved ${id}-${field.key}-hint`"
              dir="auto"
              autocomplete="off"
              :class="CONTROL"
              @input="form[field.key] = ($event.target as HTMLInputElement).value"
            />
          </template>
          <SavedValue
            v-if="changed.includes(field.key)"
            :id="`${id}-${field.key}-saved`"
            :by="valuesBy"
            :value="savedValue(field)"
          />
          <p
            v-if="field.hint"
            :id="`${id}-${field.key}-hint`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ field.hint }}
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
        {{ other ? t("conflict.saveAgain") : saveText }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
