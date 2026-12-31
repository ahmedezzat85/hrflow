<script setup lang="ts">
// The manager decisions about a ticket's money (PAY-2), and asking for one: each with a written reason. Opened from the
// ticket and from "Decisions and unpaid". The backend answers a second press with nothing changed.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { answered, money } from "../ticket/offers";
import SegmentedChoice from "../ticket/SegmentedChoice.vue";
import { spent } from "../ticket/sessions";
import type { MoneyAsk } from "./money";

const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const asked = ref<MoneyAsk | null>(null);
const choice = ref<"yes" | "no" | "">("yes");
const reason = ref("");
const saving = ref(false);
const problem = ref("");

const mode = computed(() => asked.value?.mode ?? "ask");
const amount = computed(() => (asked.value?.amount && asked.value.currency
  ? money(asked.value.amount, asked.value.currency) : ""));
/** Two answers to choose from: a release that was asked for, or going on after a reversed payment. */
const options = computed(() => {
  if (mode.value === "decide") {
    return [{ value: "yes" as const, label: t("money.decide.release") },
      { value: "no" as const, label: t("money.decide.keep") }];
  }
  if (mode.value === "reversal") {
    return [{ value: "yes" as const, label: t("money.reversal.continue") },
      { value: "no" as const, label: t("money.reversal.pause") }];
  }
  return null;
});
const confirm = computed(() => {
  if (mode.value === "waive") {
    return amount.value ? t("money.waive.confirm", { amount: amount.value }) : t("money.waive.button");
  }
  return t(mode.value === "ask" ? "money.ask.confirm" : "money.confirm");
});

async function open(ask: MoneyAsk): Promise<void> {
  asked.value = ask;
  choice.value = "yes";
  reason.value = problem.value = "";
  await dialog.value?.open();
}

function send(ask: MoneyAsk, why: string) {
  const ticket_id = ask.ticketId;
  const offer = { params: { path: { ticket_id, offer_id: ask.offerId ?? "" } }, body: { reason: why } };
  const charge = { ticket_id, charge_id: ask.chargeId ?? "" };
  if (ask.mode === "ask") return api.POST("/api/desk/tickets/{ticket_id}/offers/{offer_id}/release-request", offer);
  if (ask.mode === "waive") {
    return api.POST("/api/desk/tickets/{ticket_id}/charges/{charge_id}/waive",
      { params: { path: charge }, body: { reason: why } });
  }
  if (ask.mode === "reversal") {
    return api.POST("/api/desk/tickets/{ticket_id}/charges/{charge_id}/reversal",
      { params: { path: charge }, body: { reason: why, choice: choice.value === "yes" ? "continue" : "pause" } });
  }
  if (ask.mode === "decide" && choice.value === "no") {
    return api.POST("/api/desk/tickets/{ticket_id}/offers/{offer_id}/keep-waiting",
      { params: offer.params, body: { reason: why, request_id: ask.requestId ?? "" } });
  }
  return api.POST("/api/desk/tickets/{ticket_id}/offers/{offer_id}/release", offer);
}

async function save(): Promise<void> {
  problem.value = "";
  if (!reason.value.trim()) return void (problem.value = t("money.refused.reason"));
  saving.value = true;
  const answer = await answered(send(asked.value!, reason.value.trim()));
  saving.value = false;
  if ("problem" in answer) return void (problem.value = t(answer.problem));
  emit("saved");
  dialog.value?.close();
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="mode === 'ask' ? 'edit' : 'warning'"
    :locked="saving"
    :title="t(`money.${mode}.title` as TextKey)"
    :text="mode === 'waive' ? t('money.waive.text') : [asked?.number, asked?.client].filter(Boolean).join(' · ')"
  >
    <div
      v-if="asked"
      class="flex flex-col gap-4"
      data-testid="money-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <dl
        v-if="mode === 'decide'"
        class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-lg bg-info-soft p-3 text-md text-info"
      >
        <template v-if="asked.by">
          <dt>{{ t("money.decide.askedBy") }}</dt>
          <dd><bdi>{{ asked.by }}</bdi></dd>
        </template>
        <template v-if="asked.why">
          <dt>{{ t("money.decide.why") }}</dt>
          <dd class="wrap-anywhere">
            <bdi>{{ asked.why }}</bdi>
          </dd>
        </template>
        <template v-if="amount">
          <dt>{{ t("money.decide.unpaid") }}</dt>
          <dd>{{ amount }}</dd>
        </template>
        <template v-if="asked.owes && asked.currency">
          <dt>{{ t("money.decide.owes") }}</dt>
          <dd>{{ money(asked.owes, asked.currency) }}</dd>
        </template>
        <dt>{{ t("money.decide.trusted") }}</dt>
        <dd>{{ t(asked.trusted ? "money.decide.yes" : "money.decide.no") }}</dd>
      </dl>
      <p
        v-if="mode === 'reversal'"
        class="rounded-lg bg-danger-soft p-3 text-md text-danger"
      >
        <span
          v-if="amount"
          class="block font-semibold"
        >{{ t("money.reversal.owed", { amount }) }}</span>
        <span v-if="asked.worked !== undefined">{{ t("money.reversal.worked", { time: spent(asked.worked) }) }}</span>
      </p>
      <SegmentedChoice
        v-if="options"
        v-model="choice"
        :label="t(`money.${mode}.choose` as TextKey)"
        :options="options"
      />
      <div>
        <label
          :for="`${uid}-reason`"
          class="field-label"
        >{{ t(mode === "ask" ? "money.ask.reason" : "money.reason") }}</label>
        <textarea
          :id="`${uid}-reason`"
          v-model="reason"
          class="field"
          rows="3"
          maxlength="2000"
          required
          :placeholder="mode === 'ask' || mode === 'waive' ? t(`money.${mode}.example`) : undefined"
        />
        <p class="text-xs text-ink-muted">
          {{ t("ticket.noPatient") }}
        </p>
      </div>
      <p
        v-if="mode === 'ask' || mode === 'waive'"
        class="text-sm text-ink-muted"
      >
        {{ t(`money.${mode}.note`) }}
      </p>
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
        :disabled="saving"
        @click="save"
      >
        {{ confirm }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
