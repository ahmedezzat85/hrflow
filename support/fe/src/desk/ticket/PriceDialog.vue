<script setup lang="ts">
// "Set price", and "Ask for more hours" on a price already accepted (PAY-1). The id is made when the window opens,
// so a second press sends once.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { answered, KINDS, money, standing, type Kind, type Offers } from "./offers";
import SegmentedChoice from "./SegmentedChoice.vue";
import type { TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage; offers: Offers }>();
const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const extra = ref(false);
const saving = ref(false);
const problem = ref("");
const newId = ref("");
const kind = ref<Kind | "">("hours");
const hours = ref<number | "">("");
const price = ref("");
const currency = ref("EGP");
const payer = ref("");
const starts = ref("");
const typed = ref<string | null>(null); // the message, once the person has changed it

const choices = computed(() => props.offers.choices);
const before = computed(() => standing(props.offers));
const rateOf = (code: string) => choices.value?.rates.find((r) => r.currency === code)?.rate ?? "";

const unit = computed(() => (extra.value ? before.value?.rate ?? "" : price.value));
const code = computed(() => (extra.value ? before.value?.currency ?? "" : currency.value));
const total = computed(() => {
  const each = Number(unit.value);
  const count = kind.value === "hours" ? Number(hours.value) : 1;
  return each > 0 && count > 0 ? each * count : null;
});
const prefilled = computed(() => {
  if (total.value === null) return "";
  const amount = money(total.value, code.value);
  if (extra.value) return t("price.message.extra", { hours: String(hours.value), amount });
  if (kind.value === "hours") return t("price.message.hours", { hours: String(hours.value), amount });
  if (kind.value === "annual") {
    return t("price.message.annual", { product: choices.value?.product_name ?? "", amount });
  }
  return t("price.message.fixed", { amount });
});
const message = computed({ get: () => typed.value ?? prefilled.value, set: (value: string) => (typed.value = value) });

watch(currency, (value) => kind.value === "hours" && (price.value = rateOf(value)));
watch(kind, (value) => (price.value = value === "hours" ? rateOf(currency.value) : ""));

async function open(more: boolean): Promise<void> {
  extra.value = more;
  newId.value = crypto.randomUUID();
  kind.value = "hours";
  hours.value = "";
  problem.value = "";
  typed.value = null;
  currency.value = "EGP";
  price.value = rateOf("EGP");
  payer.value = choices.value?.payers[0]?.id ?? "";
  starts.value = choices.value?.today ?? "";
  await dialog.value?.open();
}

async function save(): Promise<void> {
  problem.value = "";
  if (kind.value === "hours" && !(Number(hours.value) > 0)) return void (problem.value = t("price.refused.hours"));
  if (total.value === null) return void (problem.value = t("price.refused.price"));
  if (!message.value.trim()) return void (problem.value = t("price.refused.message"));
  if (kind.value === "annual" && !starts.value) return void (problem.value = t("price.refused.starts"));
  saving.value = true;
  const text = message.value.trim();
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Without a clipboard the text is still in the ticket's conversation.
  }
  const answer = await answered(api.POST("/api/desk/tickets/{ticket_id}/offers", {
    params: { path: { ticket_id: props.ticket.id } },
    body: { id: newId.value, kind: kind.value as Kind, extra: extra.value,
            hours: kind.value === "hours" ? Number(hours.value) : null,
            price: extra.value ? null : String(price.value), currency: extra.value ? "" : currency.value,
            billed_to_id: extra.value ? "" : payer.value,
            cover_starts: kind.value === "annual" ? starts.value : null, message: text } }));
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
    :title="t(extra ? 'price.askHours' : 'price.set')"
    :text="`${ticket.number} · ${ticket.title}`"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="price-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <p
        v-if="extra && before?.rate && before.currency"
        class="rounded-lg bg-info-soft p-3 text-md text-info"
      >
        {{ t("price.eachExtra", { amount: money(before.rate, before.currency) }) }}
      </p>
      <SegmentedChoice
        v-if="!extra"
        v-model="kind"
        :label="t('price.kind')"
        label-hidden
        :options="KINDS.map((value) => ({ value, label: t(`price.kinds.${value}` as TextKey) }))"
      />
      <div v-if="kind === 'hours'">
        <label
          :for="`${uid}-hours`"
          class="field-label"
        >{{ t(extra ? "price.extraHours" : "price.hours") }}</label>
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
      <template v-if="!extra">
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
          >{{ t(`price.priceOf.${kind || 'fixed'}` as TextKey, { currency }) }}</label>
          <input
            :id="`${uid}-price`"
            v-model="price"
            type="number"
            min="0.01"
            step="0.01"
            class="field"
            required
          >
          <p
            v-if="kind === 'hours'"
            class="text-xs text-ink-muted"
          >
            {{ t("price.rateHint") }}
          </p>
        </div>
        <div v-if="kind === 'annual'">
          <label
            :for="`${uid}-starts`"
            class="field-label"
          >{{ t("price.starts") }}</label>
          <input
            :id="`${uid}-starts`"
            v-model="starts"
            type="date"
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
          <p
            v-if="choices?.payers.some((p) => p.distributor)"
            class="text-xs text-ink-muted"
          >
            {{ t("price.payerHint") }}
          </p>
        </div>
      </template>
      <div>
        <label
          :for="`${uid}-message`"
          class="field-label"
        >{{ t("price.theMessage") }}</label>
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
      <div
        v-if="total !== null"
        class="rounded-xl bg-info-soft p-4 text-md text-info"
        data-testid="price-total"
      >
        <p class="font-semibold">
          {{ t("price.beforeTax", { amount: money(total, code) }) }}
        </p>
        <p>{{ t("price.notUntilPaid") }}</p>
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
        {{ t("price.send") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
