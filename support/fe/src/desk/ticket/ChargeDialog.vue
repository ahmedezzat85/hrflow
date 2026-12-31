<script setup lang="ts">
// "Charge for this job": the price of a critical job, set after the work (PAY-2). Nobody has to accept it, and Finance
// is asked at once. The id is made when the window opens, so a second press charges once.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { answered, money, type Offers } from "./offers";
import SegmentedChoice from "./SegmentedChoice.vue";
import { spent } from "./sessions";
import type { TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage; offers: Offers }>();
const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const saving = ref(false);
const problem = ref("");
const newId = ref("");
const kind = ref<"hours" | "fixed" | "">("hours");
const hours = ref<number | "">("");
const price = ref("");
const currency = ref("EGP");
const payer = ref("");
const typed = ref<string | null>(null); // the message, once the person has changed it

const choices = computed(() => props.offers.choices);
const rateOf = (code: string) => choices.value?.rates.find((r) => r.currency === code)?.rate ?? "";
const total = computed(() => {
  const count = kind.value === "hours" ? Number(hours.value) : 1;
  return Number(price.value) > 0 && count > 0 ? Number(price.value) * count : null;
});
const prefilled = computed(() => (total.value === null ? ""
  : t("money.charge.message", { number: props.ticket.number, amount: money(total.value, currency.value) })));
const message = computed({ get: () => typed.value ?? prefilled.value, set: (value: string) => (typed.value = value) });

watch(currency, (value) => kind.value === "hours" && (price.value = rateOf(value)));
watch(kind, (value) => (price.value = value === "hours" ? rateOf(currency.value) : ""));

async function open(): Promise<void> {
  newId.value = crypto.randomUUID();
  kind.value = "hours";
  currency.value = "EGP";
  price.value = rateOf("EGP");
  hours.value = Math.max(1, Math.ceil(props.offers.worked_seconds / 3600));
  payer.value = choices.value?.payers[0]?.id ?? "";
  problem.value = "";
  typed.value = null;
  await dialog.value?.open();
}

async function save(): Promise<void> {
  problem.value = "";
  if (kind.value === "hours" && !(Number(hours.value) > 0)) return void (problem.value = t("price.refused.hours"));
  if (total.value === null) return void (problem.value = t("price.refused.price"));
  if (!message.value.trim()) return void (problem.value = t("price.refused.message"));
  saving.value = true;
  const text = message.value.trim();
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Without a clipboard the text is still in the ticket's conversation.
  }
  const answer = await answered(api.POST("/api/desk/tickets/{ticket_id}/offers/charge", {
    params: { path: { ticket_id: props.ticket.id } },
    body: { id: newId.value, kind: kind.value as "hours" | "fixed",
            hours: kind.value === "hours" ? Number(hours.value) : null, price: String(price.value),
            currency: currency.value, billed_to_id: payer.value, message: text } }));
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
    icon="edit"
    :locked="saving"
    :title="t('money.charge.title')"
    :text="`${ticket.number} · ${t('money.charge.text')}`"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="charge-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <p class="text-md">
        {{ t("money.charge.recorded", { time: spent(offers.worked_seconds), sessions: String(offers.sessions) }) }}
      </p>
      <SegmentedChoice
        v-model="kind"
        :label="t('price.kind')"
        label-hidden
        :options="[{ value: 'hours', label: t('money.charge.hours') }, { value: 'fixed', label: t('price.kinds.fixed') }]"
      />
      <div v-if="kind === 'hours'">
        <label
          :for="`${uid}-hours`"
          class="field-label"
        >{{ t("money.charge.toCharge") }}</label>
        <input
          :id="`${uid}-hours`"
          v-model="hours"
          type="number"
          min="1"
          max="200"
          step="1"
          class="field"
          required
        >
      </div>
      <div>
        <label
          :for="`${uid}-currency`"
          class="field-label"
        >{{ t("price.currency") }}</label>
        <SelectField
          :id="`${uid}-currency`"
          v-model="currency"
          :options="(choices?.rates ?? []).map((r) => ({ value: r.currency, label: r.currency }))"
        />
      </div>
      <div>
        <label
          :for="`${uid}-price`"
          class="field-label"
        >{{ t(kind === "hours" ? "price.priceOf.hours" : "price.priceOf.fixed", { currency }) }}</label>
        <input
          :id="`${uid}-price`"
          v-model="price"
          type="number"
          min="0.01"
          step="0.01"
          class="field"
          required
        >
      </div>
      <div>
        <label
          :for="`${uid}-payer`"
          class="field-label"
        >{{ t("price.billedTo") }}</label>
        <SelectField
          :id="`${uid}-payer`"
          v-model="payer"
          :options="(choices?.payers ?? []).map((p) => ({ value: p.id, label: p.name }))"
        />
      </div>
      <div>
        <label
          :for="`${uid}-message`"
          class="field-label"
        >{{ t("money.charge.theMessage") }}</label>
        <textarea
          :id="`${uid}-message`"
          v-model="message"
          class="field"
          rows="3"
          maxlength="2000"
          required
        />
        <p class="text-xs text-ink-muted">
          {{ t("ticket.noPatient") }}
        </p>
      </div>
      <div class="rounded-xl bg-warning-soft p-4 text-md text-warning">
        <p class="font-semibold">
          {{ t("money.charge.atOnce") }}
        </p>
        <p>{{ t("money.charge.noAcceptance") }}</p>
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
        :disabled="saving"
        @click="save"
      >
        {{ t("money.charge.send") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
