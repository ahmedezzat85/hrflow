<script setup lang="ts">
// The buttons of a ticket, by where it stands (TKT-4), and the lines that say why it closes or cannot close yet.
// There is no status menu.
import { computed, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { t, type TextKey } from "@/i18n";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import AddToFaultDialog from "../faults/AddToFaultDialog.vue";
import ReportDialog from "../faults/ReportDialog.vue";
import AssignDialog from "./AssignDialog.vue";
import { REPORT_NEEDED, send, VERSION_NEEDED, type Changed, type Step } from "./step";
import StepDialog, { type Kind } from "./StepDialog.vue";
import { moment, TONES, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage; quiet?: boolean }>(); // quiet: another button is the main one
const emit = defineEmits<{ saved: [page: TicketPage]; changed: []; blocked: [step: Omit<Step, "version">, why: string] }>();

const session = useSession();
const may = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const dialog = ref<InstanceType<typeof StepDialog> | null>(null);
const assign = ref<InstanceType<typeof AssignDialog> | null>(null);
const menu = ref<HTMLDetailsElement | null>(null);
const report = ref<InstanceType<typeof ReportDialog> | null>(null);
const fault = ref<InstanceType<typeof AddToFaultDialog> | null>(null);
const saving = ref(false);
const problem = ref("");
const other = ref<Changed | null>(null);

const status = computed(() => props.ticket.status);
const working = computed(() => status.value === "open" || status.value === "waiting");
const unfinished = computed(() => status.value !== "closed"
  && (!props.ticket.product_name || props.ticket.around.needs_bought));

watch(() => props.ticket.id, () => {
  problem.value = "";
  other.value = null;
});

/** A step that asks for nothing. */
async function press(step: Step["step"], more: Partial<Step> = {}): Promise<void> {
  problem.value = "";
  other.value = null;
  saving.value = true;
  const answer = await send(props.ticket.id, { step, version: props.ticket.version, ...more });
  saving.value = false;
  if ("page" in answer) emit("saved", answer.page);
  else if ("detail" in answer && (answer.detail === VERSION_NEEDED || answer.detail === REPORT_NEEDED)) {
    emit("blocked", { step, ...more }, answer.detail);
  }
  else if ("changed" in answer) {
    other.value = answer.changed;
    emit("changed");
  } else problem.value = t(answer.problem);
}

function addToFault(): void {
  menu.value?.removeAttribute("open");
  void fault.value?.open();
}

function show(kind: Kind): void {
  menu.value?.removeAttribute("open");
  void dialog.value?.open(kind);
}

const fill = () => show(props.ticket.product_name ? "close" : "product");
</script>

<template>
  <div class="flex flex-col gap-3">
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
    <div
      v-if="may"
      class="flex flex-wrap items-center gap-2"
      data-testid="ticket-actions"
    >
      <slot />
      <SaveButton
        v-if="status === 'new'"
        primary
        :disabled="saving"
        @click="press('take')"
      >
        {{ t("ticketLife.take") }}
      </SaveButton>
      <SaveButton
        v-if="working"
        :primary="!quiet"
        @click="show('resolve')"
      >
        {{ t("ticketLife.resolve.save") }}
      </SaveButton>
      <SaveButton
        v-if="working"
        @click="show('wait')"
      >
        {{ t("ticketLife.wait.save") }}
      </SaveButton>
      <SaveButton
        v-if="status === 'waiting'"
        :disabled="saving"
        @click="press('open')"
      >
        {{ t("ticketLife.setOpen") }}
      </SaveButton>
      <SaveButton
        v-if="status === 'resolved'"
        :disabled="saving"
        @click="press('reopen')"
      >
        {{ t("ticketLife.reopen") }}
      </SaveButton>
      <SaveButton
        v-if="status === 'resolved'"
        :disabled="saving"
        @click="press('close', { close_reason: 'solved' })"
      >
        {{ t("ticketLife.closeNow") }}
      </SaveButton>
      <SaveButton
        v-if="status !== 'closed'"
        @click="assign?.open()"
      >
        {{ t("ticketLife.assign") }}
      </SaveButton>
      <SaveButton
        v-if="ticket.around.takes_report"
        @click="report?.open()"
      >
        {{ t("faults.report.title") }}
      </SaveButton>
      <details
        v-if="status !== 'closed'"
        ref="menu"
        class="relative"
      >
        <summary class="btn btn-outline cursor-pointer list-none">
          {{ t("ticketLife.more") }}
        </summary>
        <div class="card absolute z-10 mt-1 flex w-60 flex-col items-stretch gap-1 p-2 max-sm:right-0">
          <button
            v-if="ticket.client && !ticket.around.fault"
            type="button"
            class="btn btn-quiet"
            @click="addToFault"
          >
            {{ t("faults.add.title") }}
          </button>
          <button
            type="button"
            class="btn btn-quiet"
            @click="show('duplicate')"
          >
            {{ t("ticketLife.duplicate.title") }}
          </button>
          <button
            type="button"
            class="btn btn-quiet"
            @click="show('close')"
          >
            {{ t("ticketLife.close.title") }}
          </button>
          <button
            type="button"
            class="btn btn-quiet"
            @click="show('details')"
          >
            {{ t("ticketLife.details.title") }}
          </button>
          <button
            type="button"
            class="btn btn-quiet"
            @click="show('product')"
          >
            {{ t("ticketLife.product.title") }}
          </button>
        </div>
      </details>
      <RouterLink
        v-if="status === 'closed' && ticket.client"
        class="btn btn-fill"
        :to="{ name: 'desk-new', query: { client: ticket.client.id, site: ticket.around.site_id ?? undefined,
                                          linked: ticket.id } }"
      >
        {{ t("ticketLife.openLinked") }}
      </RouterLink>
    </div>

    <button
      v-if="!may && ticket.around.takes_report"
      type="button"
      class="btn btn-outline self-start"
      @click="report?.open()"
    >
      {{ t("faults.report.title") }}
    </button>
    <ReportDialog
      ref="report"
      :ticket-id="ticket.id"
      @saved="emit('changed')"
    />
    <p
      v-if="status === 'resolved' && ticket.around.closes_at"
      :class="['rounded-lg p-3 text-md', TONES.info]"
      data-testid="closes-at"
    >
      {{ t("ticketLife.closesAt", { at: moment(ticket.around.closes_at) }) }}
    </p>
    <p
      v-if="status === 'closed' && ticket.around.close_reason"
      :class="['rounded-lg p-3 text-md', TONES.info]"
      data-testid="closed-note"
    >
      {{ t("ticketLife.closedNote", { reason: t(`ticketLife.reasons.${ticket.around.close_reason}` as TextKey) }) }}
      <RouterLink
        v-if="ticket.around.duplicate_of"
        class="link"
        :to="{ name: 'desk-ticket', params: { id: ticket.around.duplicate_of.id } }"
      >
        {{ t("ticketLife.firstWas", { number: ticket.around.duplicate_of.number }) }}
      </RouterLink>
    </p>
    <p
      v-if="unfinished"
      :class="['flex flex-wrap items-center gap-3 rounded-lg p-3 text-md', TONES.warning]"
      data-testid="cannot-close"
    >
      <span class="grow">{{ t("ticketLife.cannotClose") }}</span>
      <button
        v-if="may"
        type="button"
        class="btn btn-outline"
        @click="fill"
      >
        {{ t("ticketLife.fillIn") }}
      </button>
    </p>

    <template v-if="may">
      <StepDialog
        ref="dialog"
        :ticket="ticket"
        @saved="emit('saved', $event)"
        @changed="emit('changed')"
        @blocked="(step, why) => emit('blocked', step, why)"
      />
      <AddToFaultDialog
        ref="fault"
        :ticket-id="ticket.id"
        @saved="emit('changed')"
      />
      <AssignDialog
        ref="assign"
        :ticket-id="ticket.id"
        @assigned="emit('saved', $event)"
        @changed="emit('changed')"
      />
    </template>
  </div>
</template>
