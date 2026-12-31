<script setup lang="ts">
// What the client said to a price (PAY-1). Accepting asks Finance for the invoice at once; declining bills nothing.
import { ref, useId } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { answered, type Offer, type OfferAnswer } from "./offers";
import SegmentedChoice from "./SegmentedChoice.vue";
import { local } from "./sessions";
import type { TicketPage } from "./ticket";

type How = NonNullable<OfferAnswer["how"]>;
const HOW: How[] = ["phone", "email", "chat", "in_person"];

const props = defineProps<{ ticket: TicketPage }>();
const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const offer = ref<Offer | null>(null);
const said = ref<"yes" | "no" | "">("yes");
const name = ref("");
const how = ref("phone");
const at = ref("");
const saving = ref(false);
const problem = ref("");
let asOpened = "";

async function open(of: Offer): Promise<void> {
  offer.value = of;
  said.value = "yes";
  name.value = problem.value = "";
  how.value = "phone";
  asOpened = at.value = local(Date.now());
  await dialog.value?.open();
}

async function save(): Promise<void> {
  problem.value = "";
  const accepted = said.value === "yes";
  if (accepted && !name.value.trim()) return void (problem.value = t("price.refused.who"));
  saving.value = true;
  const answer = await answered(api.POST("/api/desk/tickets/{ticket_id}/offers/{offer_id}/answer", {
    params: { path: { ticket_id: props.ticket.id, offer_id: offer.value!.id } },
    body: { accepted, name: name.value.trim(), how: how.value as How,
            at: at.value && at.value !== asOpened ? new Date(at.value).toISOString() : null } }));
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
    :title="t('price.answer')"
    :text="`${ticket.number} · ${ticket.title}`"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="answer-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <SegmentedChoice
        v-model="said"
        :label="t('price.said')"
        :options="[{ value: 'yes', label: t('price.accepted') }, { value: 'no', label: t('price.declined') }]"
      />
      <div>
        <label
          :for="`${uid}-name`"
          class="field-label"
        >{{ t(said === "yes" ? "price.name" : "price.nameOptional") }}</label>
        <input
          :id="`${uid}-name`"
          v-model="name"
          class="field"
          maxlength="200"
        >
      </div>
      <div>
        <label
          :for="`${uid}-how`"
          class="field-label"
        >{{ t("price.how") }}</label>
        <SelectField
          :id="`${uid}-how`"
          v-model="how"
          :options="HOW.map((value) => ({ value, label: t(`price.hows.${value}` as TextKey) }))"
        />
      </div>
      <div>
        <label
          :for="`${uid}-at`"
          class="field-label"
        >{{ t("price.when") }}</label>
        <input
          :id="`${uid}-at`"
          v-model="at"
          type="datetime-local"
          class="field"
          required
        >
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
        {{ t(said === "no" ? "price.saveDeclined" : "price.saveAccepted") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
