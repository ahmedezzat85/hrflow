<script setup lang="ts">
// Add or replace the signed file (FileAdd, FileReplace). Nothing is sent until the person has ticked that the file has
// no patient information.
import { ref, useId } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { sendFile, type Doc } from "./documents";
import PdfPick from "./PdfPick.vue";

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
        class="min-w-0"
      >
        <PdfPick
          v-model:file="file"
          v-model:checked="checked"
          :limit="t('signedFile.limit')"
          :check-note="t('signedFile.noPatientsNote')"
          @problem="problem = $event"
        />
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
