<script setup lang="ts">
// "Ask Finance to link" (BIL-3d): the invoice number the import gave, which can be corrected, sent for the accountant
// to confirm. Nothing is invoiced.
import { ref, useId } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText } from "../contract";
import { refusedReason, type Target } from "./billing";
import { askToLink, LONGEST_NUMBER, sendableNumber, type ToLink } from "./link";

// `tried`: the server may have changed, whatever it answered. `asked`: the request is saved.
const emit = defineEmits<{ tried: []; asked: [target: Target] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const group = ref<ToLink | null>(null);
const number = ref("");
const busy = ref(false);
const problem = ref("");
const changed = ref(false); // someone else saved meanwhile: close and look again
let request = "";
let opening = 0;

async function open(which: ToLink): Promise<void> {
  opening += 1;
  group.value = which;
  request = crypto.randomUUID();
  number.value = which.invoice_number ?? "";
  problem.value = "";
  changed.value = busy.value = false;
  await dialog.value?.open();
}

async function submit(): Promise<void> {
  const which = group.value;
  if (busy.value || changed.value || !which || !sendableNumber(number.value) || session.savesBlocked) return;
  const mine = opening;
  busy.value = true;
  problem.value = "";
  const done = await askToLink(which.agreement_id, which.version,
    [{ id: request, invoice_number: number.value.trim(), line_ids: which.line_ids }]);
  emit("tried");
  const here = mine === opening;
  if (here) busy.value = false;
  if ("ok" in done) {
    if (here) dialog.value?.close();
    emit("asked", { id: which.agreement_id, number: which.number, client: which.client_name });
  } else if (!here) return;
  else if ("other" in done) changed.value = true;
  else problem.value = "refused" in done ? refusedReason(done.refused.detail) : done.problem;
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="box"
    :title="t('billing.link.title')"
    :text="group ? `${group.number} · ${group.client_name}` : ''"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="link-invoice"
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
      <div
        v-if="group?.refusal"
        class="rounded-lg bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink wrap-anywhere"
      >
        <p class="font-semibold">
          <bdi>{{ group.refusal.by || t("billing.again.finance") }}</bdi> · {{ dateText(group.refusal.on, "long") }}
        </p>
        <p
          dir="auto"
          class="whitespace-pre-line"
        >
          {{ group.refusal.reason }}
        </p>
      </div>
      <div>
        <label
          :for="`${id}-number`"
          class="field-label"
        >{{ t("billing.link.number") }}
          <span class="field-note">{{ t("client.required") }}</span></label>
        <input
          :id="`${id}-number`"
          v-model="number"
          :maxlength="LONGEST_NUMBER"
          required
          dir="auto"
          autocomplete="off"
          class="field"
        >
      </div>
      <p class="rounded-lg bg-brand-wash p-3 text-sm">
        {{ t("billing.link.stays") }}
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
        :disabled="busy || changed || !sendableNumber(number)"
      >
        {{ t("billing.link.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
