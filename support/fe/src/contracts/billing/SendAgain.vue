<script setup lang="ts">
// "Refused by Finance" and "Send again" (BIL-2b): who refused, when and why, and, for a person who may ask, a new
// request with what is billed now. The browser makes its id, so pressing again after a lost answer does not send twice.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, moneyText } from "../contract";
import { sent } from "../dealSteps";
import { refusedReason, type RefusedRequest, type RefusedTarget } from "./billing";
import { askToLink, LONGEST_NUMBER, sendableNumber } from "./link";

// `tried`: the server may have changed, whatever it answered. `sentAgain`: the new request is saved.
// `linkAsked`: these lines were invoiced already, and Finance is asked to link the invoice (BIL-3d).
const emit = defineEmits<{ tried: []; sentAgain: [target: RefusedTarget]; linkAsked: [target: RefusedTarget] }>();

const id = useId();
const session = useSession();
const mayAsk = computed(() => session.person?.permissions.has("contracts.billing.request") ?? false);
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const target = ref<RefusedTarget>({ id: "", number: "", client: "", requestId: "" });
const found = ref<RefusedRequest | null>(null);
const billedTo = ref("");
const note = ref("");
const busy = ref(false);
const problem = ref("");
const changed = ref(false); // someone else saved meanwhile: close and look again
const invoiced = ref(false); // "it is invoiced already"
const number = ref("");
let request = "";
let linkRequest = "";
let opening = 0;

const about = computed(() => [target.value.client, target.value.number,
  found.value?.lines.length ? moneyText(found.value.total, found.value.currency) : ""].filter(Boolean).join(" · "));
const payers = computed(() => [
  ...(found.value?.billed_to_id ? [] : [{ value: "", label: t("billing.again.choose"), disabled: true }]),
  ...(found.value?.payers ?? []).map((one) => ({ value: one.id,
    label: one.id === found.value?.client_id ? t("billing.theClient") : one.name })),
]);
const sendable = computed(() => mayAsk.value && !!found.value?.lines.length);

async function open(which: RefusedTarget): Promise<void> {
  const mine = ++opening;
  target.value = which;
  request = crypto.randomUUID();
  linkRequest = crypto.randomUUID();
  invoiced.value = false;
  found.value = null;
  billedTo.value = note.value = number.value = problem.value = "";
  changed.value = busy.value = false;
  await dialog.value?.open();
  const { data } = await api.GET("/api/billing/requests/{request_id}",
    { params: { path: { request_id: which.requestId } } }).catch(() => ({ data: undefined }));
  if (mine !== opening) return;
  found.value = data ?? null;
  billedTo.value = data?.billed_to_id ?? "";
  if (!data) problem.value = t("billing.again.unread");
}

async function link(): Promise<void> {
  const seen = found.value;
  if (busy.value || changed.value || !sendable.value || !seen || !sendableNumber(number.value)
    || session.savesBlocked) return;
  const mine = opening;
  const which = target.value;
  busy.value = true;
  problem.value = "";
  const done = await askToLink(which.id, seen.version,
    [{ id: linkRequest, invoice_number: number.value.trim(), line_ids: seen.lines.map((line) => line.line_id) }]);
  emit("tried");
  const here = mine === opening;
  if (here) busy.value = false;
  if ("ok" in done) {
    if (here) dialog.value?.close();
    emit("linkAsked", which);
  } else if (!here) return;
  else if ("other" in done) changed.value = true;
  else problem.value = "refused" in done ? refusedReason(done.refused.detail) : done.problem;
}

async function submit(): Promise<void> {
  if (invoiced.value) return link();
  const seen = found.value;
  if (busy.value || changed.value || !sendable.value || !seen || !billedTo.value || session.savesBlocked) return;
  const mine = opening;
  const which = target.value;
  busy.value = true;
  problem.value = "";
  const done = await sent(api.POST("/api/billing/requests/{request_id}/send-again", {
    params: { path: { request_id: which.requestId } },
    body: { id: request, version: seen.version, billed_to_id: billedTo.value, note: note.value.trim() || null },
  }));
  emit("tried");
  const here = mine === opening;
  if (here) busy.value = false;
  if ("ok" in done) {
    if (here) dialog.value?.close();
    emit("sentAgain", which);
  } else if (!here) return;
  else if ("other" in done) changed.value = true;
  else problem.value = "refused" in done ? refusedReason(done.refused.detail) : done.problem;
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="warning"
    :title="t('billing.again.title')"
    :text="about"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="send-again"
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
      <p
        v-if="!found && !problem"
        role="status"
      >
        {{ t("billing.again.reading") }}
      </p>
      <template v-if="found">
        <div class="rounded-lg bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink wrap-anywhere">
          <p class="font-semibold">
            <bdi v-if="found.refusal.by">{{ t("billing.again.by", { name: found.refusal.by }) }}</bdi>
            <span v-else>{{ t("billing.again.finance") }}</span>
            · {{ dateText(found.refusal.on, "long") }}
          </p>
          <p
            dir="auto"
            class="whitespace-pre-line"
          >
            {{ found.refusal.reason }}
          </p>
        </div>
        <p v-if="!found.lines.length">
          {{ t("billing.again.nothing") }}
        </p>
        <template v-else-if="mayAsk">
          <label class="flex items-center gap-2">
            <input
              v-model="invoiced"
              type="checkbox"
            >
            {{ t("billing.link.already") }}
          </label>
          <div v-if="invoiced">
            <label
              :for="`${id}-number`"
              class="field-label"
            >{{ t("billing.link.number") }}
              <span class="field-note">{{ t("client.required") }}</span></label>
            <input
              :id="`${id}-number`"
              v-model="number"
              :maxlength="LONGEST_NUMBER"
              dir="auto"
              autocomplete="off"
              class="field"
            >
          </div>
          <div v-if="!invoiced">
            <label
              :for="`${id}-billed`"
              class="field-label"
            >{{ t("billing.billedTo") }}
              <span class="field-note">{{ t("client.required") }}</span></label>
            <SelectField
              :id="`${id}-billed`"
              v-model="billedTo"
              :options="payers"
              required
            />
          </div>
          <div v-if="!invoiced">
            <label
              :for="`${id}-note`"
              class="field-label"
            >{{ t("billing.again.note") }}
              <span class="field-note">{{ t("billing.again.optional") }}</span></label>
            <textarea
              :id="`${id}-note`"
              v-model="note"
              rows="2"
              maxlength="2000"
              dir="auto"
              class="field"
              :placeholder="t('billing.again.example')"
            />
          </div>
          <p
            v-if="found.later && !invoiced"
            class="text-sm"
          >
            {{ t("billing.ask.later", { count: String(found.later) }) }}
          </p>
          <p class="rounded-lg bg-brand-wash p-3 text-sm">
            {{ t("billing.again.stays") }}
          </p>
        </template>
      </template>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t(sendable ? "client.cancel" : "clientSearch.close") }}
      </button>
      <SaveButton
        v-if="sendable"
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || changed || (invoiced ? !sendableNumber(number) : !billedTo)"
      >
        {{ t(invoiced ? "billing.link.button" : "billing.again.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
