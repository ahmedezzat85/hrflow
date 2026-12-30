<script setup lang="ts">
// A file in the thread (TKT-6): its name, size and whether it may be opened; or the line that stands for a deleted one.
// Only a file that was found clean has "Open".
import { computed, ref } from "vue";

import { t } from "@/i18n";
import { useSession } from "@/shared/session";

import { openFile, sizeText, type ThreadFile } from "./files";

const props = defineProps<{ file: ThreadFile; ticketId: string; author: string | null }>();
const emit = defineEmits<{ purge: [file: ThreadFile] }>();
const session = useSession();
const mayPurge = computed(() => session.person?.permissions.has("desk.file.purge") ?? false);
const failed = ref(false);
const opening = ref(false);

async function open(): Promise<void> {
  if (opening.value) return;
  opening.value = true;
  failed.value = !await openFile(props.ticketId, props.file);
  opening.value = false;
}
</script>

<template>
  <p
    v-if="file.state === 'deleted'"
    class="text-base text-ink-strong italic wrap-anywhere"
    dir="auto"
    data-testid="file-deleted"
  >
    {{ t("files.deleted", { name: author ?? t("ticket.someone"), reason: file.deleted_reason ?? "" }) }}
  </p>
  <div
    v-else
    data-testid="file-line"
  >
    <div class="flex flex-wrap items-center gap-2">
      <p class="min-w-0 grow text-base text-ink-strong">
        <bdi class="font-semibold wrap-anywhere">{{ file.name }}</bdi>
        · {{ sizeText(file.size) }}
        <span
          v-if="file.state !== 'ready'"
          :class="['pill ml-1 whitespace-nowrap', file.state === 'refused' ? 'bg-danger-soft text-danger' : 'bg-warning-soft text-warning']"
        >{{ t(file.state === "refused" ? "files.refused" : "files.waiting") }}</span>
      </p>
      <button
        v-if="file.state === 'ready'"
        type="button"
        class="btn btn-outline"
        :aria-label="t('files.openNamed', { name: file.name ?? '' })"
        :disabled="opening"
        @click="open"
      >
        {{ t("files.open") }}
      </button>
      <button
        v-if="mayPurge"
        type="button"
        class="btn btn-quiet"
        :aria-label="t('files.purgeNamed', { name: file.name ?? '' })"
        @click="emit('purge', file)"
      >
        {{ t("files.purge") }}
      </button>
    </div>
    <p
      v-if="failed"
      role="alert"
      class="text-sm text-danger"
    >
      {{ t("files.notOpened") }}
    </p>
  </div>
</template>
