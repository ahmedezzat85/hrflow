<script setup lang="ts" generic="T extends string">
// One choice of a few, side by side. Real radio buttons: the arrows move between them.
import { useId } from "vue";

defineProps<{ label: string; options: { value: T; label: string }[]; note?: string; labelHidden?: boolean }>();
const model = defineModel<T | "">({ required: true });
const id = useId();
</script>

<template>
  <fieldset
    class="min-w-0"
    :aria-describedby="note ? `${id}-note` : undefined"
  >
    <legend :class="labelHidden ? 'sr-only' : 'field-label'">
      {{ label }}
    </legend>
    <p
      v-if="note"
      :id="`${id}-note`"
      class="mb-1.5 text-xs text-ink-muted"
    >
      {{ note }}
    </p>
    <div class="inline-flex max-w-full flex-wrap gap-1 rounded-xl border border-fv-line bg-fv-canvas p-1">
      <label
        v-for="option in options"
        :key="option.value"
        :class="['relative flex min-h-7 cursor-pointer items-center rounded-lg px-3 text-sm font-semibold max-md:min-h-11 has-focus-visible:outline-2 has-focus-visible:outline-accent',
                 model === option.value ? 'bg-surface text-accent-text shadow-card' : 'text-ink-muted']"
      >
        <input
          v-model="model"
          type="radio"
          :name="id"
          :value="option.value"
          class="absolute inset-0 cursor-pointer opacity-0"
        >
        {{ option.label }}
      </label>
    </div>
  </fieldset>
</template>
