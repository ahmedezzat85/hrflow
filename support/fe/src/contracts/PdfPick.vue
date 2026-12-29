<script setup lang="ts">
// Choosing the signed PDF, and the statement that it has no patient information. The statement is about one file:
// every new choice or drop clears it. Used by the contract's page and by the new contract form.
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { MOST_BYTES } from "./documents";

defineProps<{ limit: string; checkNote: string }>();
const file = defineModel<File | null>("file", { required: true });
const checked = defineModel<boolean>("checked", { required: true });
const emit = defineEmits<{ problem: [text: string] }>();

function choose(chosen: File | undefined): void {
  if (!chosen) return;
  const problem = chosen.size > MOST_BYTES ? t("signedFile.tooLarge")
    : chosen.name.toLowerCase().endsWith(".pdf") ? "" : t("signedFile.notPdf");
  checked.value = false;
  file.value = problem ? null : chosen;
  emit("problem", problem);
}

function picked(event: Event): void {
  const field = event.target as HTMLInputElement;
  choose(field.files?.[0]);
  field.value = ""; // the same file, corrected, can be chosen again
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-4">
    <label
      class="block cursor-pointer rounded-lg border border-dashed border-fv-line p-6 text-center focus-within:border-accent"
      data-testid="drop-file"
      @dragover.prevent
      @drop.prevent="choose($event.dataTransfer?.files[0])"
    >
      <AppIcon
        name="import"
        class="mx-auto text-accent-text"
      />
      <span class="block font-semibold text-accent-text wrap-anywhere">{{ file ? file.name : t("signedFile.drop") }}</span>
      <span class="block text-sm text-ink-muted">{{ limit }}</span>
      <input
        type="file"
        accept="application/pdf,.pdf"
        class="sr-only"
        @change="picked"
      >
    </label>
    <label class="flex items-start gap-3">
      <input
        v-model="checked"
        type="checkbox"
        class="mt-1 size-4 shrink-0"
        :disabled="!file"
      >
      <span>
        <span class="block font-semibold text-ink-strong">{{ t("signedFile.noPatients") }}</span>
        <span class="block text-sm text-ink-muted">{{ checkNote }}</span>
      </span>
    </label>
  </div>
</template>
