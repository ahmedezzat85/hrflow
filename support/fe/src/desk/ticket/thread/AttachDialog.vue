<script setup lang="ts">
// "Attach a file" (TKT-6). Nothing is sent until the person has ticked that the file has no patient details; the tick
// is about one file, so every new choice or drop clears it.
import { ref, useId } from "vue";

import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { MOST_BYTES, sendFile, sizeText, type Place } from "./files";
import type { Thread } from "./thread";

const props = defineProps<{ ticketId: string; number: string }>();
const emit = defineEmits<{ saved: [thread: Thread, place: Place]; stale: [] }>();

const REFUSED: Record<string, TextKey> = {
  "medical image": "files.medicalImage",
  "type not accepted": "files.notAccepted",
  "empty file": "files.empty",
  "did not pass the check": "files.failedCheck",
  "too large": "files.tooLarge",
  "ticket is closed": "thread.closed",
  "client is archived": "thread.archived",
  "already added": "thread.alreadySaved",
};

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const place = ref<Place>({ channel: "team" });
const file = ref<File | null>(null);
const checked = ref(false);
const busy = ref(false);
const problem = ref("");
let entryId = ""; // one for each chosen file: a second try adds nothing twice
let opening = 0; // an answer that comes after the window was closed or opened again changes nothing in it

function open(where: Place): void {
  place.value = where;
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
  const large = chosen.size > MOST_BYTES;
  checked.value = false;
  file.value = large ? null : chosen;
  problem.value = large ? t("files.tooLarge") : "";
  entryId = crypto.randomUUID();
}

function picked(event: Event): void {
  const field = event.target as HTMLInputElement;
  choose(field.files?.[0]);
  field.value = ""; // the same file, corrected, can be chosen again
}

async function save(): Promise<void> {
  if (busy.value || !file.value || !checked.value) return;
  const mine = opening;
  const where = place.value;
  busy.value = true;
  problem.value = "";
  let thread: Thread | undefined;
  let why = "";
  try {
    const answer = await sendFile(props.ticketId, entryId, where, file.value);
    thread = answer.data;
    why = answer.response.status === 413 ? "too large"
      : String((answer.error as { detail?: unknown } | undefined)?.detail ?? "");
  } catch {
    why = ""; // No answer: it may or may not be saved. Sending the same file again adds nothing twice.
  }
  if (mine !== opening) {
    emit("stale");
    return;
  }
  if (thread) {
    dialog.value?.close();
    emit("saved", thread, where);
    return;
  }
  problem.value = t(REFUSED[why] ?? "files.failed");
  if (why === "ticket is closed" || why === "client is archived") emit("stale");
  busy.value = false;
}
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="attach"
    :title="t('files.attachTitle')"
    :text="t(place.channel === 'team' ? 'files.toTeam' : 'files.toClient', { number })"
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
        :title="t('files.notSaved')"
        :text="problem"
      />
      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-4"
      >
        <div>
          <p class="font-semibold text-ink-strong">
            {{ t("files.choose") }}
          </p>
          <p class="mb-2 text-sm text-ink-muted">
            {{ t("files.scannersRefused") }}
          </p>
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
            <span class="block font-semibold text-ink-strong wrap-anywhere">
              <template v-if="file"><bdi>{{ file.name }}</bdi> · {{ sizeText(file.size) }}</template>
              <template v-else>{{ t("files.drop") }}</template>
            </span>
            <span class="block text-sm text-ink-muted">{{ t(file ? "files.dropAnother" : "files.limit") }}</span>
            <input
              type="file"
              class="sr-only"
              :aria-label="t('files.choose')"
              @change="picked"
            >
          </label>
        </div>
        <label class="flex items-center gap-3 rounded-lg border border-fv-line p-3 has-checked:border-accent has-checked:bg-info-soft">
          <input
            v-model="checked"
            type="checkbox"
            class="size-4 shrink-0"
            :disabled="!file"
          >
          <span class="text-ink-strong">{{ t("files.noPatients") }}</span>
        </label>
      </fieldset>
      <p class="text-sm text-ink-muted">
        {{ t("files.later") }}
      </p>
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
        :disabled="busy || !file || !checked"
      >
        {{ t("files.attach") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
