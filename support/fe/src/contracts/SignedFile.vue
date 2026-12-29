<script setup lang="ts">
// The "Signed contract" card of a contract's page (CON-10): the file, its earlier versions, adding and replacing.
// A file can be opened only once it has been checked; the server decides that, the card only says it.
import { computed, onMounted, ref } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";

import { addedText, listFiles, notAdded, openFile, type Doc } from "./documents";
import SignedFileDialog from "./SignedFileDialog.vue";

const props = defineProps<{ agreementId: string; where: string; mayWrite: boolean }>();

const files = ref<Doc[] | null>(null);
const failed = ref(false);
const unsent = notAdded.get(props.agreementId);
notAdded.delete(props.agreementId);
const refused = ref(unsent === "refused"); // the file just sent did not pass, and was not saved
const lost = ref(unsent === "failed"); // the contract was saved, its file was not
const notOpened = ref(false);
const form = ref<InstanceType<typeof SignedFileDialog> | null>(null);
const earlierWindow = ref<InstanceType<typeof AppDialog> | null>(null);
let asked = 0;

const current = computed(() => files.value?.[0]);
const earlier = computed(() => files.value?.slice(1) ?? []);

async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  notOpened.value = false;
  const data = await listFiles(props.agreementId).then((a) => a.data).catch(() => undefined);
  if (mine !== asked) return;
  if (data) files.value = data.files;
  else failed.value = true;
}
onMounted(read);

function saved(now: Doc[]): void {
  asked++; // an older read must not put the earlier list back
  files.value = now;
  refused.value = lost.value = false;
  failed.value = false;
}

async function open(doc: Doc): Promise<void> {
  notOpened.value = !(await openFile(props.agreementId, doc));
}

function add(): void {
  refused.value = lost.value = false;
  form.value?.open();
}

const about = (doc: Doc): string => {
  if (doc.state === "waiting") return t("signedFile.waiting");
  if (doc.state === "refused") return t("signedFile.blocked");
  const date = addedText(doc.added_at);
  return doc.added_by ? t("signedFile.addedBy", { date, name: doc.added_by }) : t("signedFile.added", { date });
};
</script>

<template>
  <section
    class="card p-4"
    data-testid="signed-file"
  >
    <h3 class="mb-3 font-semibold text-ink-strong">
      {{ t("signedFile.title") }}
    </h3>
    <div
      v-if="refused"
      role="alert"
      class="mb-3 rounded-lg bg-fv-area-danger-bg p-4 text-fv-area-danger-ink"
    >
      <p class="font-semibold">
        {{ t("signedFile.refusedTitle") }}
      </p>
      <p class="text-sm">
        {{ t("signedFile.refusedText") }}
      </p>
    </div>
    <p
      v-if="lost && files && !current"
      role="alert"
      class="mb-3 rounded-lg bg-fv-area-danger-bg p-3 text-sm text-fv-area-danger-ink"
    >
      {{ t("signedFile.savedWithout") }}
    </p>
    <p
      v-if="notOpened"
      role="alert"
      class="mb-3 text-sm text-fv-area-danger-ink"
    >
      {{ t("signedFile.notOpened") }}
    </p>
    <div
      v-if="failed"
      role="alert"
      class="flex flex-wrap items-center gap-3"
    >
      <span>{{ t("signedFile.notRead") }}</span>
      <button
        type="button"
        class="btn btn-outline btn-row"
        @click="read"
      >
        {{ t("signedFile.again") }}
      </button>
    </div>
    <p
      v-else-if="!files"
      class="text-ink-muted"
    >
      {{ t("signedFile.reading") }}
    </p>
    <div
      v-else
      class="flex flex-wrap items-center gap-3 rounded-lg border border-fv-line p-3"
    >
      <AppIcon name="contracts" />
      <div class="min-w-0 grow basis-48">
        <p class="font-semibold text-ink-strong wrap-anywhere">
          <bdi>{{ current ? current.name : t("signedFile.none") }}</bdi>
        </p>
        <p class="text-sm text-ink-muted wrap-anywhere">
          {{ current ? about(current) : t("signedFile.limit") }}
        </p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button
          v-if="current?.state === 'ready'"
          type="button"
          class="btn btn-outline btn-row"
          @click="open(current)"
        >
          {{ t("signedFile.open") }}
        </button>
        <button
          v-if="current?.state === 'waiting'"
          type="button"
          class="btn btn-outline btn-row"
          @click="read"
        >
          {{ t("signedFile.checkAgain") }}
        </button>
        <button
          v-if="mayWrite"
          type="button"
          class="btn btn-outline btn-row"
          @click="add"
        >
          {{ t(current ? "signedFile.replace" : refused ? "signedFile.another" : "signedFile.add") }}
        </button>
      </div>
    </div>
    <button
      v-if="earlier.length && !failed"
      type="button"
      class="link mt-3 font-semibold"
      @click="earlierWindow?.open()"
    >
      {{ t("signedFile.earlier", { count: String(earlier.length) }) }}
    </button>

    <AppDialog
      ref="earlierWindow"
      icon="edit"
      :title="t('signedFile.earlierTitle')"
      :text="where"
    >
      <p
        v-if="notOpened"
        role="alert"
        class="mb-3 text-sm text-fv-area-danger-ink"
      >
        {{ t("signedFile.notOpened") }}
      </p>
      <ul class="divide-y divide-fv-line rounded-lg border border-fv-line">
        <li
          v-for="doc in earlier"
          :key="doc.id"
          class="flex flex-wrap items-center gap-3 p-3"
        >
          <div class="min-w-0 grow basis-48">
            <p class="font-semibold text-ink-strong wrap-anywhere">
              <bdi>{{ doc.name }}</bdi>
            </p>
            <p class="text-sm text-ink-muted">
              {{ about(doc) }}
            </p>
          </div>
          <button
            v-if="doc.state === 'ready'"
            type="button"
            class="btn btn-outline btn-row"
            :aria-label="t('signedFile.openNamed', { name: doc.name })"
            @click="open(doc)"
          >
            {{ t("signedFile.open") }}
          </button>
        </li>
      </ul>
      <p class="mt-3 text-sm">
        {{ t("signedFile.recorded") }}
      </p>
      <template #buttons>
        <button
          type="button"
          class="btn btn-quiet"
          @click="earlierWindow?.close()"
        >
          {{ t("signedFile.close") }}
        </button>
      </template>
    </AppDialog>
    <SignedFileDialog
      v-if="mayWrite"
      ref="form"
      :agreement-id="agreementId"
      :where="where"
      :replacing="!!current"
      @saved="saved"
      @refused="refused = true"
      @stale="read"
    />
  </section>
</template>
