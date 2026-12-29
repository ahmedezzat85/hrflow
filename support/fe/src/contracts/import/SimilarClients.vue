<script setup lang="ts">
// The names of the file that a person has to match to a client, one group of choices for each name.
import { ref, watch } from "vue";

import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { NEW_CLIENT, optionNote, rowList, type Choice } from "./preview";

const props = defineProps<{ choices: Choice[]; disabled: boolean }>();
defineEmits<{ choose: [key: string, value: string] }>();

// The radios follow this copy, so that each new answer of the server sets them again, also when it says the same.
const picked = ref<Record<string, string | null>>({});
watch(() => props.choices, (all) => {
  picked.value = Object.fromEntries(all.map((choice) => [choice.key, choice.chosen]));
}, { immediate: true });

const options = (choice: Choice) => [
  ...choice.options.map((o) => ({
    value: o.id,
    title: t("import.useClient", { name: o.name }),
    note: optionNote(o),
  })),
  {
    value: NEW_CLIENT,
    title: t("import.newClient", { name: choice.name }),
    note: t(choice.rows.length === 1 ? "import.fromRow" : "import.fromRows", { rows: rowList(choice.rows) }),
  },
];
</script>

<template>
  <section
    class="card mb-4 p-4"
    aria-labelledby="similar-heading"
  >
    <div class="mb-3 flex items-center gap-3">
      <span class="tile bg-fv-area-violet-bg text-fv-area-violet-ink"><AppIcon name="clients" /></span>
      <h3
        id="similar-heading"
        class="card-title"
      >
        {{ t("import.similar") }}
      </h3>
    </div>
    <fieldset
      v-for="choice in choices"
      :key="choice.key"
      class="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2"
      :disabled="disabled"
    >
      <legend class="sr-only">
        {{ choice.name }}
      </legend>
      <p
        v-if="!choice.chosen"
        class="font-semibold text-ink-strong md:col-span-2"
      >
        {{ t("import.chooseOne", { name: choice.name }) }}
      </p>
      <label
        v-for="option in options(choice)"
        :key="option.value"
        :class="['flex cursor-pointer items-start gap-3 rounded-lg border px-4 py-2.5',
                 picked[choice.key] === option.value ? 'border-accent bg-brand-wash' : 'border-fv-line']"
      >
        <input
          v-model="picked[choice.key]"
          type="radio"
          class="mt-1 accent-accent"
          :name="`client-${choice.key}`"
          :value="option.value"
          @change="$emit('choose', choice.key, option.value)"
        >
        <span class="min-w-0 wrap-anywhere">
          <span class="block font-semibold text-ink-strong">{{ option.title }}</span>
          <span class="block text-xs text-ink-muted">{{ option.note }}</span>
        </span>
      </label>
    </fieldset>
  </section>
</template>
