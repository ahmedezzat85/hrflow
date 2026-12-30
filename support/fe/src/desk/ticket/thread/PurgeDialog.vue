<script setup lang="ts">
// "Delete this file for good?" (TKT-6), for a support manager. The reason stays with the ticket.
import { ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { ThreadFile } from "./files";
import type { Thread } from "./thread";

const props = defineProps<{ ticketId: string; number: string }>();
const emit = defineEmits<{ saved: [thread: Thread]; stale: [] }>();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const file = ref<ThreadFile | null>(null);
const reason = ref("");
const busy = ref(false);
const problem = ref("");
let opening = 0;

function open(chosen: ThreadFile): void {
  file.value = chosen;
  reason.value = "";
  busy.value = false;
  problem.value = "";
  opening++;
  void dialog.value?.open();
}
defineExpose({ open });

async function save(): Promise<void> {
  if (busy.value || !file.value || !reason.value.trim()) return;
  const mine = opening;
  busy.value = true;
  problem.value = "";
  let thread: Thread | undefined;
  try {
    thread = (await api.POST("/api/desk/tickets/{ticket_id}/files/{file_id}/purge", {
      params: { path: { ticket_id: props.ticketId, file_id: file.value.id } }, body: { reason: reason.value } })).data;
  } catch {
    thread = undefined; // No answer: deleting it again is harmless.
  }
  if (mine !== opening) {
    emit("stale");
    return;
  }
  if (thread) {
    dialog.value?.close();
    emit("saved", thread);
    return;
  }
  problem.value = t("files.notDeleted");
  busy.value = false;
}
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="attach"
    :title="t('files.purgeTitle')"
    :text="t('files.purgeText', { number, name: file?.name ?? '' })"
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
        :title="t('files.stillThere')"
        :text="problem"
      />
      <div class="rounded-xl border border-danger bg-danger-soft p-3 text-danger">
        <p class="font-semibold">
          {{ t("files.noUndo") }}
        </p>
        <p class="text-sm">
          {{ t("files.noUndoText") }}
        </p>
      </div>
      <div>
        <label
          :for="`${id}-why`"
          class="field-label"
        >{{ t("files.why") }} <span
          class="text-danger"
          aria-hidden="true"
        >*</span></label>
        <textarea
          :id="`${id}-why`"
          v-model="reason"
          class="field"
          dir="auto"
          rows="2"
          maxlength="1000"
          required
          :aria-describedby="`${id}-hint`"
          :disabled="busy"
        />
        <p
          :id="`${id}-hint`"
          class="text-sm text-ink-muted"
        >
          {{ t("files.whyHint") }}
        </p>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("files.cancel") }}
      </button>
      <SaveButton
        primary
        type="submit"
        :form="id"
        :disabled="busy || !reason.trim()"
      >
        {{ t("files.purge") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
