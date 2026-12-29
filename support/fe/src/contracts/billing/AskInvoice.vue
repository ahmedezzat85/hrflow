<script setup lang="ts">
// "Ask for invoice" (BIL-1b): shows what will be asked for, as it is now, and sends it once. The browser makes the
// request's id, so pressing again after a lost answer does not ask twice.
import { ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, moneyText, periodText } from "../contract";
import { sent } from "../dealSteps";
import { refusedReason, type BillingDue, type Target } from "./billing";

// `tried`: the server may have changed, whatever it answered. `asked`: the request is saved.
const emit = defineEmits<{ tried: []; asked: [target: Target] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const target = ref<Target>({ id: "", number: "", client: "" });
const due = ref<BillingDue | null>(null);
const busy = ref(false);
const problem = ref("");
const changed = ref(false); // someone else saved meanwhile: close and look again
let request = "";
let opening = 0;

async function open(which: Target): Promise<void> {
  const mine = ++opening;
  target.value = which;
  request = crypto.randomUUID();
  due.value = null;
  problem.value = "";
  changed.value = busy.value = false;
  await dialog.value?.open();
  const { data } = await api.GET("/api/billing/contracts/{agreement_id}", { params: { path: { agreement_id: which.id } } })
    .catch(() => ({ data: undefined }));
  if (mine !== opening) return;
  due.value = data ?? null;
  if (!data) problem.value = t("billing.ask.unread");
  else if (!data.lines.length) problem.value = t("billing.ask.nothing");
}

async function submit(): Promise<void> {
  const seen = due.value;
  if (busy.value || changed.value || !seen?.lines.length || session.savesBlocked) return;
  const mine = opening;
  const which = target.value;
  busy.value = true;
  problem.value = "";
  const done = await sent(api.POST("/api/billing/contracts/{agreement_id}",
    { params: { path: { agreement_id: which.id } }, body: { id: request, version: seen.version } }));
  emit("tried");
  const here = mine === opening;
  if (here) busy.value = false;
  // Closed first: the browser gives the focus back to the button on closing, and `asked` takes it from there.
  if ("ok" in done) {
    if (here) dialog.value?.close();
    emit("asked", which);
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
    :title="t('billing.ask.title')"
    :text="`${target.number} · ${target.client}`"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="ask-invoice"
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
        v-if="!due && !problem"
        role="status"
      >
        {{ t("billing.ask.reading") }}
      </p>
      <template v-if="due?.lines.length">
        <p class="wrap-anywhere">
          {{ t("billing.ask.to") }} <bdi class="font-semibold text-ink-strong">{{ due.billed_to_name }}</bdi>
        </p>
        <ul class="divide-y divide-fv-line">
          <li
            v-for="line in due.lines"
            :key="line.line_id"
            class="flex flex-wrap items-baseline justify-between gap-x-4 py-2"
          >
            <span class="min-w-0 wrap-anywhere">
              <span class="block font-semibold text-ink-strong"><bdi>{{ line.product_name }}</bdi></span>
              <span class="block text-sm text-ink-muted">
                <bdi>{{ line.site_name }}</bdi> · {{ periodText(line.start_date, line.end_date) }}
              </span>
              <span
                v-if="line.ended_on"
                class="block text-sm font-semibold text-fv-area-ochre-ink"
              >{{ t("billing.ask.ended", { day: dateText(line.ended_on) }) }}</span>
            </span>
            <span>{{ moneyText(line.amount, due.currency) }}</span>
          </li>
        </ul>
        <p class="flex justify-between gap-4 font-semibold text-ink-strong">
          <span>{{ t("contractPage.total") }}</span>
          <span data-testid="ask-total">{{ moneyText(due.total, due.currency) }}</span>
        </p>
        <p
          v-if="due.later"
          class="text-sm"
        >
          {{ t("billing.ask.later", { count: String(due.later) }) }}
        </p>
        <div class="rounded-lg bg-brand-wash p-3">
          <p class="font-semibold text-ink-strong">
            {{ t("dealStep.next") }}
          </p>
          <ul class="ml-5 list-disc text-sm">
            <li>{{ t("billing.ask.draft") }}</li>
            <li>{{ t("billing.ask.stays") }}</li>
          </ul>
        </div>
      </template>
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
        :disabled="busy || changed || !due?.lines.length"
      >
        {{ t("billing.ask.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
