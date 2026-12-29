<script setup lang="ts">
// "Mark as agreed", "Mark as lost" and "Back to proposed": each asks once, says what happens next, and sends the
// version the window opened on. If the contract changes, the window stops: the person checks the page and opens it again.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moneyText, periodText, siteSummary, type ContractPage } from "./contract";
import { liveLines, refusedText, sent, type SavedByOther } from "./dealSteps";

export type Step = "agree" | "lost" | "back";

// `mayFill`: what is missing can be added from here.
const props = defineProps<{ contract: ContractPage; refresh: () => Promise<ContractPage | null>; mayFill?: boolean }>();
// `unread`: it is saved, but the page could not be read again, so what is on the screen is old.
const emit = defineEmits<{ done: [step: Step]; unread: []; fill: [] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const step = ref<Step>("agree");
const reason = ref("");
const owner = ref("");
const followUp = ref("");
const owners = ref<{ value: string; label: string }[]>([]);
const busy = ref(false);
const problem = ref("");
const other = ref<SavedByOther | null>(null);
const seen = ref(0); // the version on the screen when the window opened
let opening = 0;

const lines = computed(() => liveLines(props.contract));
const checks = computed(() => {
  const c = props.contract;
  const sites = [...new Set(lines.value.map((line) => line.site_name))];
  const count = lines.value.length === 1 ? t("contractPage.oneLine")
    : t("contractPage.lines", { count: String(lines.value.length) });
  const check = (name: "products" | "price" | "dates" | "billedTo", value: string | false) =>
    ({ label: t(`dealStep.agree.${name}`), ok: value !== false, text: value || t(`dealStep.agree.missing.${name}`) });
  return [
    check("products", lines.value.length > 0 && `${count}: ${siteSummary(sites)}`),
    // As the server has it: a total of nothing is no price.
    check("price", c.total !== null && /[1-9]/.test(c.total)
      && t("dealStep.agree.beforeTax", { total: moneyText(c.total, c.currency) })),
    check("dates", !!(c.start_date && c.end_date) && periodText(c.start_date, c.end_date)),
    check("billedTo", c.billed_to_name ?? false),
  ];
});
const ready = computed(() => checks.value.every((one) => one.ok));
const askOwner = computed(() => step.value === "back" && !(props.contract.owner_id && props.contract.follow_up_on));
const expected = computed(() => (step.value === "back" ? "agreed" : "proposed"));
const moved = computed(() => props.contract.status !== expected.value);
// `other` also when the page could not be read again after someone else's save.
const changed = computed(() => !!other.value || props.contract.version !== seen.value);
const stopped = computed(() => moved.value || changed.value);

const title = computed(() => (step.value === "agree" && !ready.value
  ? t("dealStep.agree.notReady") : t(`dealStep.${step.value}.title`)));
const next = computed(() => {
  if (step.value === "lost") return [t("dealStep.lost.closes"), t("dealStep.lost.final")];
  const count = String(lines.value.length);
  const one = lines.value.length === 1;
  if (step.value === "agree") {
    return [one ? t("dealStep.agree.heldOne") : t("dealStep.agree.held", { count }), t("dealStep.agree.release"),
      t("dealStep.agree.fixed")];
  }
  return [one ? t("dealStep.back.freedOne") : t("dealStep.back.freed", { count }), t("dealStep.back.change"),
    t("dealStep.back.history")];
});

async function open(which: Step): Promise<void> {
  const mine = ++opening;
  step.value = which;
  seen.value = props.contract.version;
  reason.value = followUp.value = owner.value = problem.value = "";
  other.value = null;
  busy.value = false;
  await dialog.value?.open();
  if (!askOwner.value) return;
  const { data } = await api.GET("/api/agreements/owners").catch(() => ({ data: undefined }));
  if (mine !== opening) return;
  if (!data) {
    problem.value = t("dealStep.ownersFailed");
    return;
  }
  owners.value = data.people.map((person) => ({ value: person.id, label: person.name }));
  owner.value = data.people.some((person) => person.id === data.me) ? data.me : "";
}

async function submit(): Promise<void> {
  if (busy.value || stopped.value || session.savesBlocked) return;
  other.value = null;
  problem.value = "";
  if (step.value === "lost" && !reason.value.trim()) {
    problem.value = t("dealStep.lost.needed");
    return;
  }
  if (askOwner.value && !(owner.value && followUp.value)) {
    problem.value = t("dealStep.ownerNeeded");
    return;
  }
  const mine = opening;
  const which = step.value;
  const agreement_id = props.contract.id;
  const version = seen.value;
  const params = { path: { agreement_id } };
  busy.value = true;
  const done = await sent(which === "agree"
    ? api.POST("/api/agreements/{agreement_id}/agree", { params, body: { version } })
    : which === "lost"
      ? api.POST("/api/agreements/{agreement_id}/lost", { params, body: { version, reason: reason.value.trim() } })
      : api.POST("/api/agreements/{agreement_id}/back-to-proposed", { params, body: { version,
        ...(askOwner.value ? { owner_id: owner.value, follow_up_on: followUp.value } : {}) } }));
  // Whatever the answer, the page is read again: it may have changed, or the save may be stored all the same.
  const now = await props.refresh();
  if (mine !== opening) return;
  busy.value = false;
  if ("ok" in done) {
    dialog.value?.close();
    emit("done", which);
    if (!now) emit("unread");
  } else if ("other" in done) other.value = done.other;
  else problem.value = "refused" in done ? refusedText(done.refused, props.contract) : done.problem;
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :icon="step === 'back' ? 'edit' : step === 'agree' && ready ? 'box' : 'warning'"
    :title="title"
    :text="`${contract.number} · ${contract.client_name}`"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="deal-step"
      class="grid gap-4"
      @submit.prevent="submit"
    >
      <NotSaved
        v-if="changed"
        :title="t(other ? 'conflict.title' : 'dealStep.notSaved')"
        :text="t('dealStep.lookAgain')"
      />
      <NotSaved
        v-if="problem || moved"
        :title="t('dealStep.notSaved')"
        :text="problem || t('dealStep.statusChanged')"
      />
      <ul
        v-if="step === 'agree'"
        class="grid gap-2"
      >
        <li
          v-for="one in checks"
          :key="one.label"
          class="flex gap-3"
        >
          <AppIcon
            :name="one.ok ? 'check' : 'close'"
            :class="['mt-1', one.ok ? 'text-fv-area-green-ink' : 'text-fv-area-danger-ink']"
          />
          <div class="min-w-0 wrap-anywhere">
            <p class="font-semibold text-ink-strong">
              {{ one.label }}<span class="sr-only">: {{ t(one.ok ? "dealStep.agree.have" : "dealStep.agree.lack") }}</span>
            </p>
            <p class="text-sm text-ink-muted">
              {{ one.text }}
            </p>
          </div>
        </li>
      </ul>
      <p v-if="step === 'back'">
        {{ t("dealStep.back.why") }}
      </p>
      <div v-if="step === 'lost'">
        <label
          :for="`${id}-reason`"
          class="field-label"
        >{{ t("dealStep.lost.why") }} <span class="field-note">{{ t("client.required") }}</span></label>
        <textarea
          :id="`${id}-reason`"
          v-model="reason"
          rows="3"
          maxlength="2000"
          required
          dir="auto"
          class="field"
          :aria-describedby="`${id}-reason-hint`"
        />
        <p
          :id="`${id}-reason-hint`"
          class="mt-1 text-sm text-ink-muted"
        >
          {{ t("dealStep.lost.hint") }}
        </p>
      </div>
      <div
        v-if="askOwner"
        class="grid gap-4 sm:grid-cols-2"
      >
        <div class="min-w-0">
          <label
            :for="`${id}-owner`"
            class="field-label"
          >{{ t("contractPage.owner") }}</label>
          <SelectField
            :id="`${id}-owner`"
            v-model="owner"
            :options="owners"
            :placeholder="t('contractPage.notChosen')"
          />
        </div>
        <div class="min-w-0">
          <label
            :for="`${id}-follow`"
            class="field-label"
          >{{ t("contractPage.followUp") }}</label>
          <input
            :id="`${id}-follow`"
            v-model="followUp"
            type="date"
            class="field"
          >
        </div>
      </div>
      <div
        v-if="step !== 'agree' || ready"
        class="rounded-lg bg-brand-wash p-3"
      >
        <p class="font-semibold text-ink-strong">
          {{ t("dealStep.next") }}
        </p>
        <ul class="ml-5 list-disc text-sm">
          <li
            v-for="line in next"
            :key="line"
          >
            {{ line }}
          </li>
        </ul>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ step === "agree" && !ready ? t("dealStep.close") : t("client.cancel") }}
      </button>
      <button
        v-if="step === 'agree' && !ready && mayFill && !stopped"
        type="button"
        class="btn btn-fill"
        @click="dialog?.close(); emit('fill')"
      >
        {{ t("editDeal.missing") }}
      </button>
      <SaveButton
        v-if="step !== 'agree' || ready"
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || stopped"
      >
        {{ t(`dealStep.${step}.button`) }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
