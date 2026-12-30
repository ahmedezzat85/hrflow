<script setup lang="ts">
// Who the ticket goes to (TKT-4), for the ticket page and the queue. It reads the ticket's owner and version itself.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { send, type Changed, type Choices } from "./step";
import type { TicketPage } from "./ticket";

const props = defineProps<{ ticketId: string }>();
const emit = defineEmits<{ assigned: [page: TicketPage]; changed: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const choices = ref<Choices | null>(null);
const picked = ref("");
const note = ref("");
const saving = ref(false);
const problem = ref("");
const other = ref<Changed | null>(null);

const offered = computed(() => choices.value?.assignees.filter((a) => a.id !== choices.value?.owner_id) ?? []);

async function read(): Promise<void> {
  const { data } = await api.GET("/api/desk/tickets/{ticket_id}/choices", {
    params: { path: { ticket_id: props.ticketId } } });
  choices.value = data ?? null;
  if (!data) problem.value = t("ticketLife.refused.failed");
}

async function open(): Promise<void> {
  choices.value = null;
  picked.value = note.value = problem.value = "";
  other.value = null;
  await dialog.value?.open();
  await read();
}

async function save(): Promise<void> {
  problem.value = "";
  other.value = null;
  if (!choices.value || !picked.value) {
    problem.value = t("ticketLife.needPerson");
    return;
  }
  saving.value = true;
  const answer = await send(props.ticketId, {
    step: "assign", version: choices.value.version, person_id: picked.value, note: note.value.trim() });
  saving.value = false;
  if ("page" in answer) {
    dialog.value?.close();
    emit("assigned", answer.page);
  } else if ("changed" in answer) {
    other.value = answer.changed;
    emit("changed");
    await read();
  } else {
    problem.value = t(answer.problem);
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="clients"
    :locked="saving"
    :title="t('ticketLife.assignTitle')"
    :text="t('ticketLife.assignText')"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="assign-dialog"
    >
      <ChangedByOther
        v-if="other"
        :saved="other"
        :marked="false"
      />
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <fieldset class="flex min-w-0 flex-col gap-1.5">
        <legend class="field-label">
          {{ t("ticketLife.person") }}
        </legend>
        <label
          v-for="person in offered"
          :key="person.id"
          class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2"
        >
          <input
            v-model="picked"
            type="radio"
            :name="uid"
            :value="person.id"
            class="accent-accent"
          >
          <bdi class="grow font-semibold text-ink-strong">{{ person.name }}</bdi>
          <span class="text-sm text-ink-muted">{{ t("ticketLife.openCount", { count: String(person.open) }) }}</span>
        </label>
      </fieldset>
      <div>
        <label
          :for="`${uid}-note`"
          class="field-label"
        >{{ t("ticketLife.noteForThem") }}</label>
        <textarea
          :id="`${uid}-note`"
          v-model="note"
          class="field"
          rows="2"
          maxlength="2000"
        />
        <p class="text-xs text-ink-muted">
          {{ t("ticket.noPatient") }}
        </p>
      </div>
    </div>
    <template #buttons>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving"
        @click="dialog?.close()"
      >
        {{ t("ticket.cancel") }}
      </button>
      <SaveButton
        primary
        :disabled="saving || !choices"
        @click="save"
      >
        {{ t("ticketLife.assign") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
