<script setup lang="ts">
// "Add to shared fault" (OPS-3): into one that is open, or a new one started from this ticket. Each ticket keeps its
// own client; nobody but staff sees them together.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { shortNumber } from "../ticket/number";
import { write, type FaultChoices } from "./faults";

const props = defineProps<{ ticketId: string }>();
const emit = defineEmits<{ saved: [] }>();

const uid = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const choices = ref<FaultChoices | null>(null);
const fault = ref(""); // empty: a new one
const title = ref("");
const product = ref("");
const lead = ref("");
const picked = ref<string[]>([]);
const saving = ref(false);
const problem = ref("");
let made = ""; // the new fault's id: a second press starts nothing more

const offered = computed(() => choices.value?.tickets.filter((one) => one.product_id === product.value
  || one.id === props.ticketId) ?? []);
const faultOptions = computed(() => [
  { value: "", label: t("faults.add.new") },
  ...(choices.value?.faults.map((one) => ({ value: one.id, label: `${one.number} · ${one.title}` })) ?? []),
]);

async function open(): Promise<void> {
  choices.value = null;
  fault.value = title.value = problem.value = "";
  picked.value = [props.ticketId];
  made = crypto.randomUUID();
  await dialog.value?.open();
  const answer = await write(() => api.GET("/api/desk/tickets/{ticket_id}/fault-choices", {
    params: { path: { ticket_id: props.ticketId } } }));
  if (!("data" in answer)) {
    problem.value = t("faults.refused.failed");
    return;
  }
  const found = answer.data;
  choices.value = found;
  product.value = found.product_id ?? "";
  fault.value = found.faults.find((one) => one.product_id === found.product_id)?.id ?? "";
  const me = found.workers.find((one) => one.name === session.person?.name);
  lead.value = me?.id ?? found.workers[0]?.id ?? "";
}

async function save(): Promise<void> {
  problem.value = "";
  if (!choices.value) return;
  if (!fault.value && (!title.value.trim() || !product.value || !lead.value)) {
    problem.value = t("faults.add.needed");
    return;
  }
  saving.value = true;
  const known = new Set(offered.value.map((one) => one.id));
  const answer = await write(() => fault.value
    ? api.POST("/api/desk/faults/{fault_id}/tickets", {
      params: { path: { fault_id: fault.value } }, body: { ticket_id: props.ticketId } })
    : api.POST("/api/desk/faults", {
      body: { id: made, title: title.value, product_id: product.value, lead_id: lead.value,
        ticket_ids: picked.value.filter((id) => known.has(id)) } }));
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
    icon="warning"
    :locked="saving"
    :title="t(fault ? 'faults.add.title' : 'faults.add.startTitle')"
    :text="t('faults.add.text')"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="fault-dialog"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        :title="t('ticketLife.notSaved')"
        :text="problem"
      />
      <template v-if="choices">
        <div v-if="choices.faults.length">
          <label
            :for="`${uid}-fault`"
            class="field-label"
          >{{ t("faults.fault") }}</label>
          <SelectField
            :id="`${uid}-fault`"
            v-model="fault"
            :options="faultOptions"
          />
        </div>
        <template v-if="!fault">
          <div>
            <label
              :for="`${uid}-title`"
              class="field-label"
            >{{ t("faults.add.titleLabel") }}<span aria-hidden="true"> *</span></label>
            <input
              :id="`${uid}-title`"
              v-model="title"
              class="field"
              maxlength="200"
              required
            >
            <p class="text-xs text-ink-muted">
              {{ t("faults.noClientNames") }}
            </p>
          </div>
          <div class="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                :for="`${uid}-product`"
                class="field-label"
              >{{ t("faults.product") }}<span aria-hidden="true"> *</span></label>
              <SelectField
                :id="`${uid}-product`"
                v-model="product"
                required
                :options="choices.products.map((one) => ({ value: one.id, label: one.name }))"
              />
            </div>
            <div>
              <label
                :for="`${uid}-lead`"
                class="field-label"
              >{{ t("faults.lead") }}<span aria-hidden="true"> *</span></label>
              <SelectField
                :id="`${uid}-lead`"
                v-model="lead"
                required
                :options="choices.workers.map((one) => ({ value: one.id, label: one.name }))"
              />
            </div>
          </div>
          <fieldset class="flex min-w-0 flex-col gap-1.5">
            <legend class="field-label">
              {{ t("faults.add.tickets") }}
            </legend>
            <p class="text-xs text-ink-muted">
              {{ t("faults.add.ownTicket") }}
            </p>
            <label
              v-for="one in offered"
              :key="one.id"
              class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2"
            >
              <input
                v-model="picked"
                type="checkbox"
                :value="one.id"
                :disabled="one.id === ticketId"
                class="accent-accent"
              >
              <bdi class="min-w-0 wrap-anywhere text-ink-strong">{{
                [shortNumber(one.number), one.client, one.site].filter(Boolean).join(" · ") }}</bdi>
            </label>
          </fieldset>
        </template>
      </template>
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
        {{ t(fault ? "faults.add.save" : "faults.add.start") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
