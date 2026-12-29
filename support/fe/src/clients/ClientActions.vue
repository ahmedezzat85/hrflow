<script setup lang="ts">
// What can be done with a client on its page: edit, archive, restore, and a manager's move. Each has its own permission.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import { useAction } from "./change";
import type { ClientPage } from "./client";
import ClientEdit from "./ClientEdit.vue";
import MoveClient from "./MoveClient.vue";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage]; addSite: [] }>();

const BUTTON = "btn btn-outline";

const edit = ref<InstanceType<typeof ClientEdit> | null>(null);
const archive = ref<InstanceType<typeof ArchiveQuestion> | null>(null);
// A manager's action (CON-12): it names contracts and cover, so it needs the right to read them too.
const session = useSession();
const mayWrite = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayMove = computed(() => ["contracts.agreement.read", "contracts.cover.release"]
  .every((permission) => session.person?.permissions.has(permission)));
const move = ref<InstanceType<typeof MoveClient> | null>(null);
const { busy, problem, run } = useAction((client) => emit("changed", client));

/** Archives or restores. */
async function change(what: "archive" | "restore"): Promise<void> {
  const wasArchived = props.client.archived_at !== null;
  const params = { path: { client_id: props.client.id } };
  const body = { version: props.client.version };
  const done = await run(props.client.id, () => (what === "archive"
    ? api.POST("/api/clients/{client_id}/archive", { params, body })
    : api.POST("/api/clients/{client_id}/restore", { params, body })), (now) => (now.archived_at !== null) !== wasArchived);
  if (!done) return;
  archive.value?.close();
  await nextTick(); // the pressed button is gone: the focus goes to the one that took its place
  document.getElementById("client-first-action")?.focus();
}

function openArchive(): void {
  problem.value = "";
  void archive.value?.open();
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap gap-2 sm:float-right sm:ml-4">
      <SaveButton
        v-if="client.archived_at && mayWrite"
        id="client-first-action"
        primary
        :disabled="busy"
        @click="change('restore')"
      >
        {{ t("client.restore") }}
      </SaveButton>
      <template v-else-if="!client.archived_at">
        <button
          v-if="mayWrite"
          id="client-first-action"
          type="button"
          :class="BUTTON"
          @click="openArchive"
        >
          {{ t("client.archive") }}
        </button>
        <button
          v-if="mayWrite"
          id="client-add-site"
          type="button"
          :class="BUTTON"
          @click="$emit('addSite')"
        >
          {{ t("client.addSiteTitle") }}
        </button>
        <!-- No phone layout is drawn for moving a duplicate. -->
        <button
          v-if="mayMove"
          type="button"
          :class="[BUTTON, 'max-sm:hidden']"
          @click="move?.open()"
        >
          {{ t("move.open") }}
        </button>
        <button
          v-if="mayWrite"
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
    <MoveClient
      v-if="mayMove && !client.archived_at"
      ref="move"
      :client="client"
    />
    <ArchiveQuestion
      ref="archive"
      :name="client.name"
      :text="t('client.archiveText')"
      :body="t('client.archiveBody')"
      :button="t('client.archive')"
      :busy="busy"
      :problem="problem"
      @archive="change('archive')"
    />
  </div>
</template>
