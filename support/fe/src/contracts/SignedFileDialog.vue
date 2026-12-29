<script setup lang="ts">
// Add or replace the signed file (FileAdd, FileReplace). Nothing is sent until the person has ticked that the file has
// no patient information.
import { ref, useId } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { MOST_BYTES, sendFile, type Doc } from "./documents";

const props = defineProps<{ agreementId: string; where: string; replacing: boolean }>();
const emit = defineEmits<{ saved: [files: Doc[]]; refused: []; stale: [] }>();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const file = ref<File | null>(null);
const checked = ref(false);
const busy = ref(false);
const problem = ref("");
let opening = 0; // an answer that comes after the window was closed or opened again changes nothing in it

function open(): void {
  file.value = null;
  checked.value = false;
  busy.value = false;
  problem.value = "";
  opening++;
  void dialog.value?.open();
}
defineExpose({ open });

function choose(chosen: File | undefined): void {
  if (!chosen || busy.value) return;
  checked.value = false; // the tick is a statement about one file
  problem.value = chosen.size > MOST_BYTES ? t("signedFile.tooLarge")
    : chosen.name.toLowerCase().endsWith(".pdf") ? "" : t("signedFile.notPdf");
  file.value = problem.value ? null : chosen;
}

function picked(event: Event): void {
  const field = event.target as HTMLInputElement;
  choose(field.files?.[0]);
  field.value = ""; // the same file, corrected, can be chosen again
}

async function save(): Promise<void> {
  if (busy.value) return;
  if (!file.value || !checked.value) {
    problem.value = t(file.value ? "signedFile.needsCheck" : "signedFile.needsFile");
    return;
  }
  const mine = opening;
  busy.value = true;
  problem.value = "";
  let status = 0;
  let files: Doc[] | undefined;
  let why: unknown;
  try {
    const answer = await sendFile(props.agreementId, file.value);
    status = answer.response.status;
    files = answer.data?.files;
    why = (answer.error as { detail?: unknown } | undefined)?.detail;
  } catch {
    status = 0; // No answer: it may or may not be saved. Sending the same file again adds no second version.
  }
  if (mine !== opening) {
    emit("stale");
    return;
  }
  if (files || why === "did not pass the check") {
    dialog.value?.close();
    if (files) emit("saved", files);
    else emit("refused");
    return;
  }
  problem.value = t(status === 413 ? "signedFile.tooLarge" : why === "not a pdf" ? "signedFile.notPdf" : "signedFile.failed");
  busy.value = false;
}
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t(replacing ? 'signedFile.replaceTitle' : 'signedFile.addTitle')"
    :text="where"
    @closed="opening++"
  >
    <form
      :id="id"
      class="flex flex-col gap-4"
      @submit.prevent="save"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('signedFile.notSaved')"
        :text="problem"
      />
      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-4"
      >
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
          <span class="block text-sm text-ink-muted">{{ t("signedFile.limit") }}</span>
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
            :disabled="!file"
            class="mt-1 size-4 shrink-0"
          >
          <span>
            <span class="block font-semibold text-ink-strong">{{ t("signedFile.noPatients") }}</span>
            <span class="block text-sm text-ink-muted">{{ t("signedFile.noPatientsNote") }}</span>
          </span>
        </label>
      </fieldset>
      <p v-if="replacing">
        {{ t("signedFile.kept") }}
      </p>
      <div class="rounded-lg bg-info-soft p-3 text-sm">
        <p class="font-semibold text-ink-strong">
          {{ t("signedFile.next") }}
        </p>
        <p class="pl-4">
          {{ t("signedFile.nextText") }}
        </p>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("signedFile.cancel") }}
      </button>
      <SaveButton
        primary
        type="submit"
        :form="id"
        :disabled="busy || !file || !checked"
      >
        {{ t("signedFile.upload") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
