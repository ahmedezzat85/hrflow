<script setup lang="ts">
// The window of one step of a ticket (TKT-4): wait, resolve, close, mark as duplicate, or change the product or the
// details. A product that is missing, and "bought through" where the backend asks for it, are filled in here too.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import ProductChoice, { type Picked } from "./ProductChoice.vue";
import { send, type Changed, type Choices, type Step } from "./step";
import type { Priority, TicketForm, TicketPage, WorkKind } from "./ticket";

export type Kind = "wait" | "resolve" | "close" | "duplicate" | "product" | "details";
type Linked = components["schemas"]["LinkedTicket"];

const props = defineProps<{ ticket: TicketPage }>();
const emit = defineEmits<{ saved: [page: TicketPage]; changed: []; report: [] }>();

const WAITS = ["client_reply", "price_or_payment", "remote_access"] as const;
const REASONS = ["solved", "client_declined", "not_our_work", "no_answer", "cancelled"] as const;
const ICONS = { wait: "lock", resolve: "edit", close: "lock", duplicate: "search", product: "box", details: "edit" } as const;

const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const needsReport = ref(false);
const kind = ref<Kind>("wait");
const note = ref("");
const reason = ref("");
const saving = ref(false);
const problem = ref("");
const other = ref<Changed | null>(null);

const form = ref<TicketForm | null>(null);
const picked = ref<Picked>({ choice: "", siteId: "", otherId: "" });
const askBought = ref(false);
const bought = ref("");
const distributor = ref("");
const distributors = ref<Choices["distributors"]>([]);

const search = ref("");
const found = ref<Linked[]>([]);
const chosen = ref("");

const priority = ref<Priority>("normal");
const workKind = ref<WorkKind>("problem");
const firstContact = ref("");

/** A moment as a datetime-local field holds it: the reader's own time. */
const local = (iso: string) => new Date(iso).toLocaleString("sv-SE").slice(0, 16).replace(" ", "T");

const finishes = computed(() => ["resolve", "close", "duplicate"].includes(kind.value));
const needsProduct = computed(() => kind.value === "product" || (finishes.value && !props.ticket.product_name));

async function loadProducts(): Promise<void> {
  if (!props.ticket.client) return;
  const { data } = await api.GET("/api/desk/ticket-form/{client_id}", {
    params: { path: { client_id: props.ticket.client.id }, query: {
      work_kind: props.ticket.work_kind, first_contact_at: props.ticket.first_contact_at,
      ...(picked.value.siteId ? { site_id: picked.value.siteId } : {}) } } });
  form.value = data ?? null;
  if (!data) problem.value = t("ticketLife.cannotChoose");
}

async function loadBought(): Promise<void> {
  askBought.value = true;
  const { data } = await api.GET("/api/desk/tickets/{ticket_id}/choices", {
    params: { path: { ticket_id: props.ticket.id } } });
  distributors.value = data?.distributors ?? [];
}

let asked = 0;
async function find(): Promise<void> {
  const mine = ++asked;
  const { data } = await api.GET("/api/desk/tickets/{ticket_id}/same-client", {
    params: { path: { ticket_id: props.ticket.id }, query: { q: search.value } } });
  if (mine === asked) found.value = data ?? [];
}
watch(search, () => void find());
watch(() => picked.value.siteId, () => needsProduct.value && void loadProducts());

async function open(which: Kind): Promise<void> {
  needsReport.value = false;
  kind.value = which;
  note.value = problem.value = search.value = chosen.value = bought.value = distributor.value = "";
  reason.value = which === "wait" ? (props.ticket.around.wait_reason ?? "client_reply") : "solved";
  other.value = null;
  form.value = null;
  found.value = [];
  askBought.value = false;
  picked.value = { choice: "", siteId: props.ticket.around.site_id ?? "", otherId: "" };
  priority.value = props.ticket.priority;
  workKind.value = props.ticket.work_kind;
  firstContact.value = local(props.ticket.first_contact_at);
  await dialog.value?.open();
  if (needsProduct.value) void loadProducts();
  if (finishes.value && props.ticket.around.needs_bought) void loadBought();
  if (which === "duplicate") void find();
}

function product(): Partial<Step> | null {
  if (!needsProduct.value) return {};
  const line = form.value?.lines.find((l) => l.id === picked.value.choice);
  if (line) return { site_id: line.site_id, product_id: line.product_id };
  if (picked.value.choice === "other" && picked.value.otherId)
    return { site_id: picked.value.siteId, product_id: picked.value.otherId };
  return null;
}

/** The steps to send, or the words for what is missing. */
function steps(): Omit<Step, "version">[] | TextKey {
  const text = note.value.trim();
  if (kind.value === "details") {
    const all: Omit<Step, "version">[] = [];
    if (priority.value !== props.ticket.priority) all.push({ step: "priority", priority: priority.value });
    if (workKind.value !== props.ticket.work_kind) all.push({ step: "work_kind", work_kind: workKind.value });
    if (firstContact.value && firstContact.value !== local(props.ticket.first_contact_at))
      all.push({ step: "first_contact", first_contact_at: new Date(firstContact.value).toISOString() });
    return all;
  }
  const filled = product();
  if (!filled) return "ticketLife.refused.product";  // here there is no "I do not know yet" to offer
  if (askBought.value && (!bought.value || (bought.value === "distributor" && !distributor.value)))
    return "ticketLife.refused.bought";
  const withBought = { ...filled, note: text,
    ...(askBought.value ? { bought: bought.value as "direct" | "distributor", distributor_id: distributor.value } : {}) };
  if (kind.value === "wait") return [{ step: "wait", wait_reason: reason.value as (typeof WAITS)[number], note: text }];
  if (kind.value === "resolve") return text ? [{ step: "resolve", ...withBought }] : "ticketLife.refused.note";
  if (kind.value === "close")
    return [{ step: "close", close_reason: reason.value as (typeof REASONS)[number], ...withBought }];
  if (kind.value === "duplicate")
    return chosen.value ? [{ step: "duplicate", of_id: chosen.value, ...withBought }] : "ticketLife.needTicket";
  return [{ step: "product", ...withBought }];
}

async function save(): Promise<void> {
  problem.value = "";
  needsReport.value = false;
  other.value = null;
  const all = steps();
  if (typeof all === "string") {
    problem.value = t(all);
    return;
  }
  saving.value = true;
  let version = props.ticket.version;
  for (const one of all) {
    const answer = await send(props.ticket.id, { ...one, version });
    if ("page" in answer) {
      version = answer.page.version;
      emit("saved", answer.page);
      continue;
    }
    saving.value = false;
    if ("changed" in answer) {
      other.value = answer.changed;
      emit("changed");
    } else {
      problem.value = t(answer.problem);
      needsReport.value = answer.detail === "incident report is needed";
      if (answer.detail === "bought through is needed") void loadBought();
    }
    return;
  }
  saving.value = false;
  dialog.value?.close();
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="ICONS[kind]"
    :locked="saving"
    :wide="needsProduct"
    :title="t(`ticketLife.${kind}.title` as TextKey)"
    :text="t(`ticketLife.${kind}.text` as TextKey)"
  >
    <div
      class="flex flex-col gap-4"
      data-testid="step-dialog"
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
      <button
        v-if="needsReport"
        type="button"
        class="btn btn-outline self-start"
        @click="dialog?.close(); emit('report')"
      >
        {{ t("faults.report.open") }}
      </button>

      <fieldset
        v-if="kind === 'wait'"
        class="flex flex-col gap-1.5"
      >
        <legend class="field-label">
          {{ t("ticketLife.waitFor") }}
        </legend>
        <label
          v-for="value in WAITS"
          :key="value"
          class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2"
        >
          <input
            v-model="reason"
            type="radio"
            :name="uid"
            :value="value"
            class="accent-accent"
          >
          {{ t(`ticketLife.waits.${value}` as TextKey) }}
        </label>
      </fieldset>

      <div v-if="kind === 'close'">
        <label
          :for="`${uid}-reason`"
          class="field-label"
        >{{ t("ticketLife.reason") }}</label>
        <SelectField
          :id="`${uid}-reason`"
          v-model="reason"
          :options="REASONS.map((value) => ({ value, label: t(`ticketLife.reasons.${value}` as TextKey) }))"
          data-testid="close-reason"
        />
      </div>

      <template v-if="kind === 'duplicate'">
        <div>
          <label
            :for="`${uid}-search`"
            class="field-label"
          >{{ t("ticketLife.firstTicket") }}</label>
          <input
            :id="`${uid}-search`"
            v-model="search"
            class="field"
            maxlength="100"
            :placeholder="t('ticketLife.searchTickets')"
          >
          <p class="text-xs text-ink-muted">
            {{ t("ticketLife.onlyClient", { name: ticket.client?.name ?? "" }) }}
          </p>
        </div>
        <label
          v-for="one in found"
          :key="one.id"
          class="flex cursor-pointer items-center gap-3 rounded-lg border border-fv-line px-3 py-2"
        >
          <input
            v-model="chosen"
            type="radio"
            :name="uid"
            :value="one.id"
            class="accent-accent"
          >
          <span class="font-semibold text-ink-strong">{{ one.number }}</span>
          <bdi class="min-w-0 grow wrap-anywhere">{{ one.title }}</bdi>
          <span class="text-sm text-ink-muted">{{ t(`ticket.status.${one.status}` as TextKey) }}</span>
        </label>
        <p v-if="!found.length">
          {{ t("ticketLife.noTickets") }}
        </p>
      </template>

      <template v-if="kind === 'details'">
        <div>
          <label
            :for="`${uid}-priority`"
            class="field-label"
          >{{ t("ticketLife.priority") }}</label>
          <SelectField
            :id="`${uid}-priority`"
            v-model="priority"
            :options="['normal', 'high', 'critical'].map((value) => ({ value, label: t(`ticket.priorities.${value}` as TextKey) }))"
            data-testid="change-priority"
          />
        </div>
        <div>
          <label
            :for="`${uid}-kind`"
            class="field-label"
          >{{ t("ticketLife.kind") }}</label>
          <SelectField
            :id="`${uid}-kind`"
            v-model="workKind"
            :options="['problem', 'request', 'installation', 'upgrade'].map((value) => ({ value, label: t(`ticket.kinds.${value}` as TextKey) }))"
            data-testid="change-kind"
          />
        </div>
        <div>
          <label
            :for="`${uid}-first`"
            class="field-label"
          >{{ t("ticket.firstContact") }}</label>
          <input
            :id="`${uid}-first`"
            v-model="firstContact"
            type="datetime-local"
            class="field"
          >
        </div>
      </template>

      <ProductChoice
        v-if="needsProduct && form"
        v-model="picked"
        :form="form"
        must-know
      />

      <template v-if="askBought">
        <div>
          <label
            :for="`${uid}-bought`"
            class="field-label"
          >{{ t("ticket.boughtLabel") }}</label>
          <SelectField
            :id="`${uid}-bought`"
            v-model="bought"
            :options="[{ value: '', label: t('ticket.choose') }, { value: 'direct', label: t('ticket.direct') },
                       { value: 'distributor', label: t('ticketLife.throughDistributor') }]"
            data-testid="bought"
          />
        </div>
        <div v-if="bought === 'distributor'">
          <label
            :for="`${uid}-distributor`"
            class="field-label"
          >{{ t("ticketLife.distributor") }}</label>
          <SelectField
            :id="`${uid}-distributor`"
            v-model="distributor"
            :options="[{ value: '', label: t('ticket.choose') }, ...distributors.map((d) => ({ value: d.id, label: d.name }))]"
          />
        </div>
      </template>

      <div v-if="kind !== 'details'">
        <label
          :for="`${uid}-note`"
          class="field-label"
        >{{ t(`ticketLife.${kind}.note` as TextKey) }}</label>
        <textarea
          :id="`${uid}-note`"
          v-model="note"
          class="field"
          rows="3"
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
        :disabled="saving"
        @click="save"
      >
        {{ t(`ticketLife.${kind}.save` as TextKey) }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
