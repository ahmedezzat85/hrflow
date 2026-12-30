<script setup lang="ts">
// A manager notes a reversed payment with a reason (BIL-3b). Cover does not stop either way.
import { ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { sent } from "../dealSteps";

export interface Reversal {
  id: string; // of the alert
  version: number;
  about: string; // the client or contract, and the amount
}

// `tried`: the server may have changed, whatever it answered. `noted`: the reason is saved.
const emit = defineEmits<{ tried: []; noted: [] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const target = ref<Reversal>({ id: "", version: 0, about: "" });
const reason = ref("");
const busy = ref(false);
const problem = ref("");
const changed = ref(false);
let opening = 0;

async function open(which: Reversal): Promise<void> {
  opening += 1;
  target.value = which;
  reason.value = problem.value = "";
  changed.value = busy.value = false;
  await dialog.value?.open();
}

function refusedText(detail: string): string {
  if (detail === "paid again") return t("billing.note.paidAgain");
  if (detail === "already noted") return t("billing.note.already");
  return t(detail === "reason is needed" ? "billing.note.needed" : "dealStep.failed");
}

async function submit(): Promise<void> {
  if (busy.value || changed.value || session.savesBlocked) return;
  if (!reason.value.trim()) {
    problem.value = t("billing.note.needed");
    return;
  }
  const mine = opening;
  busy.value = true;
  problem.value = "";
  const done = await sent(api.POST("/api/billing/alerts/{alert_id}/note", {
    params: { path: { alert_id: target.value.id } },
    body: { version: target.value.version, reason: reason.value.trim() },
  }));
  emit("tried");
  const here = mine === opening;
  if (here) busy.value = false;
  if ("ok" in done) {
    if (here) dialog.value?.close();
    emit("noted");
  } else if (!here) return;
  else if ("other" in done) changed.value = true;
  else problem.value = "refused" in done ? refusedText(done.refused.detail) : done.problem;
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="warning"
    :title="t('billing.note.title')"
    :text="target.about"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="note-reversal"
      class="grid gap-4"
      @submit.prevent="submit"
    >
      <NotSaved
        v-if="changed"
        :title="t('conflict.title')"
        :text="t('dealStep.lookAgain')"
      />
      <NotSaved
        v-if="problem"
        :title="t('dealStep.notSaved')"
        :text="problem"
      />
      <div>
        <label
          :for="`${id}-reason`"
          class="field-label"
        >{{ t("billing.note.reason") }} <span class="field-note">{{ t("client.required") }}</span></label>
        <textarea
          :id="`${id}-reason`"
          v-model="reason"
          rows="3"
          maxlength="2000"
          dir="auto"
          class="field"
          required
        />
      </div>
      <p class="rounded-lg bg-brand-wash p-3 text-sm">
        {{ t("billing.note.stays") }}
      </p>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("client.cancel") }}
      </button>
      <SaveButton
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || changed"
      >
        {{ t("billing.note.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
