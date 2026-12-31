<script setup lang="ts">
// "Update all clients" (OPS-3): one message, sent to each contact about their own ticket only. Nothing is sent by
// Support Desk: the person copies it, sends it, and marks it as sent on every ticket.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { shortNumber } from "../ticket/number";
import { write, type FaultPage } from "./faults";

const props = defineProps<{ fault: FaultPage }>();
const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const text = ref("");
const saving = ref(false);
const problem = ref("");
const copied = ref(false);
let batch = ""; // one for the message: a second press records nothing more

const receivers = computed(() => props.fault.ticket_list.filter((one) => one.status !== "closed"));

async function open(): Promise<void> {
  text.value = problem.value = "";
  copied.value = false;
  batch = crypto.randomUUID();
  await dialog.value?.open();
}

async function copy(): Promise<void> {
  problem.value = "";
  try {
    await navigator.clipboard.writeText(text.value.trim());
    copied.value = true;
  } catch {
    problem.value = t("thread.copyFailed");
  }
}

async function save(): Promise<void> {
  problem.value = "";
  if (!text.value.trim()) {
    problem.value = t("faults.update.needed");
    return;
  }
  saving.value = true;
  const answer = await write(() => api.POST("/api/desk/faults/{fault_id}/update", {
    params: { path: { fault_id: props.fault.id } }, body: { id: batch, text: text.value } }));
  saving.value = false;
  if ("data" in answer) {
    dialog.value?.close();
    emit("saved");
  } else problem.value = "problem" in answer ? answer.problem : t("faults.refused.failed");
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :locked="saving"
    :title="t('faults.update.title')"
    :text="`${fault.number} · ${t('faults.update.text', { count: String(receivers.length) })}`"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="update-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <div>
        <label
          :for="`${uid}-text`"
          class="field-label"
        >{{ t("faults.update.message") }}</label>
        <textarea
          :id="`${uid}-text`"
          v-model="text"
          class="field"
          rows="5"
          maxlength="10000"
          @input="copied = false"
        />
        <p class="text-xs text-ink-muted">
          {{ t("faults.noClientNames") }} {{ t("ticket.noPatient") }}
        </p>
      </div>
      <div class="rounded-lg bg-info-soft p-3 text-md text-info">
        <p class="font-semibold">
          {{ t("faults.update.each") }}
        </p>
        <ul class="mt-1">
          <li
            v-for="one in receivers"
            :key="one.id"
            class="wrap-anywhere"
          >
            <bdi>{{ [shortNumber(one.number), one.client, one.contact].filter(Boolean).join(" · ") }}</bdi>
          </li>
        </ul>
      </div>
    </div>
    <template #buttons>
      <span
        role="status"
        class="grow text-sm text-success"
      >{{ copied ? t("faults.copied") : "" }}</span>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving"
        @click="dialog?.close()"
      >
        {{ t("ticket.cancel") }}
      </button>
      <button
        type="button"
        class="btn btn-outline"
        :disabled="saving || !text.trim()"
        @click="copy"
      >
        {{ t("faults.update.copy") }}
      </button>
      <SaveButton
        primary
        :disabled="saving || !receivers.length"
        @click="save"
      >
        {{ t("faults.update.mark", { count: String(receivers.length) }) }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
