<script setup lang="ts">
// What can be done with a client on its page: edit, archive, restore. Shown only to a person who may change clients.
import { computed, nextTick, onBeforeUnmount, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import ClientEdit from "./ClientEdit.vue";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage] }>();

const BUTTON = "rounded-lg border border-field-outline bg-surface px-4 py-2 font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const edit = ref<InstanceType<typeof ClientEdit> | null>(null);
const archive = ref<InstanceType<typeof AppDialog> | null>(null);
const busy = ref(false);
const problem = ref("");
let gone = false;
onBeforeUnmount(() => (gone = true));

/** Archives or restores. When someone changed the client meanwhile, the page shows it and the person decides again. */
async function change(what: "archive" | "restore"): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  problem.value = "";
  const params = { path: { client_id: props.client.id } };
  const body = { version: props.client.version };
  const wasArchived = props.client.archived_at !== null;
  let done = await outcome(what === "archive"
    ? api.POST("/api/clients/{client_id}/archive", { params, body })
    : api.POST("/api/clients/{client_id}/restore", { params, body }));
  let why = "problem" in done ? done.problem : "";
  if ("other" in done) {
    done = await outcome(api.GET("/api/clients/{client_id}", { params }));
    // When the other person did the same, there is nothing left to do.
    if (!("client" in done)) why = t("client.failed");
    else if ((done.client.archived_at !== null) === wasArchived) why = t("client.changedMeanwhile");
  }
  if (gone) return;
  busy.value = false;
  problem.value = why;
  if (!why) archive.value?.close();
  if (!("client" in done)) return;
  emit("changed", done.client);
  if (why) return;
  await nextTick(); // the pressed button is gone: the focus goes to the one that took its place
  document.getElementById("client-first-action")?.focus();
}

function openArchive(): void {
  problem.value = "";
  void archive.value?.open();
}
</script>

<template>
  <div v-if="mayChange">
    <div class="mb-3 flex flex-wrap gap-2 sm:float-right sm:ml-4">
      <SaveButton
        v-if="client.archived_at"
        id="client-first-action"
        primary
        :disabled="busy"
        @click="change('restore')"
      >
        {{ t("client.restore") }}
      </SaveButton>
      <template v-else>
        <button
          id="client-first-action"
          type="button"
          :class="BUTTON"
          @click="openArchive"
        >
          {{ t("client.archive") }}
        </button>
        <button
          type="button"
          :class="BUTTON"
          @click="edit?.open()"
        >
          {{ t("client.edit") }}
        </button>
      </template>
    </div>
    <NotSaved
      v-if="problem && client.archived_at"
      class="clear-both mb-4"
      :title="t('client.notSaved')"
      :text="problem"
    />
    <ClientEdit
      ref="edit"
      :client="client"
      @changed="$emit('changed', $event)"
    />
    <AppDialog
      ref="archive"
      icon="warning"
      :title="t('client.archiveTitle', { name: client.name })"
      :text="t('client.archiveText')"
    >
      <NotSaved
        v-if="problem"
        class="mb-4"
        :title="t('client.notSaved')"
        :text="problem"
      />
      <p>{{ t("client.archiveBody") }}</p>
      <template #buttons>
        <button
          type="button"
          class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          @click="archive?.close()"
        >
          {{ t("client.cancel") }}
        </button>
        <SaveButton
          primary
          :disabled="busy"
          @click="change('archive')"
        >
          {{ t("client.archive") }}
        </SaveButton>
      </template>
    </AppDialog>
  </div>
</template>
