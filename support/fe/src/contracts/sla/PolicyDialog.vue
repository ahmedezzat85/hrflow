<script setup lang="ts">
// Which SLA policy one contract uses (CON-7). The window reads the choices each time it opens. A reason is needed. When
// the contract or the policy changed meanwhile nothing is stored: the window reads again and the person saves again.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { duration, type Policy } from "./sla";

const props = defineProps<{ agreementId: string; where: string }>();
const emit = defineEmits<{ saved: [now: components["schemas"]["ContractPolicy"]] }>();

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const current = ref<components["schemas"]["ContractPolicy"] | null>(null);
const chosen = ref("");
const reason = ref("");
const problem = ref("");
const busy = ref(false);
let opened = 0;

const changedChoice = computed(() => !!chosen.value && chosen.value !== current.value?.policy_id);

/** Reads the contract's policy and the choices; false when there was no answer. The person's choice is kept. */
async function read(turn: number): Promise<boolean> {
  let found: components["schemas"]["ContractPolicy"] | undefined;
  try {
    found = (await api.GET("/api/agreements/{agreement_id}/sla",
      { params: { path: { agreement_id: props.agreementId } } })).data;
  } catch {
    found = undefined;
  }
  if (turn !== opened || !found) return false;
  current.value = found;
  const offered = (id: string) => found.choices.some((one) => one.id === id);
  if (!offered(chosen.value)) chosen.value = offered(found.policy_id) ? found.policy_id : "";
  return true;
}

async function open(): Promise<void> {
  const turn = ++opened;
  current.value = null;
  chosen.value = "";
  reason.value = "";
  problem.value = "";
  busy.value = false;
  await dialog.value?.open();
  if (!(await read(turn)) && turn === opened) problem.value = t("contractPolicy.problem.notRead");
}

const critical = (policy: Policy) => t("sla.targetLine", {
  priority: t("sla.priority.critical"),
  first: duration(policy.targets.critical.first_reply_minutes),
  solved: duration(policy.targets.critical.solution_minutes),
});

async function save(): Promise<void> {
  const seen = current.value;
  const policy = seen?.choices.find((one) => one.id === chosen.value);
  if (!seen || !policy || !changedChoice.value || busy.value) return;
  problem.value = "";
  if (!reason.value.trim()) {
    problem.value = t("sla.problem.reasonNeeded");
    return;
  }
  const turn = opened;
  busy.value = true;
  try {
    const { data, response } = await api.PUT("/api/agreements/{agreement_id}/sla", {
      params: { path: { agreement_id: props.agreementId } },
      body: { version: seen.version, policy_id: policy.id, policy_version: policy.version, reason: reason.value },
    });
    if (data) {
      busy.value = false; // a locked window would open again
      dialog.value?.close();
      emit("saved", data);
    } else if (response.status === 409 || response.status === 422) {
      const loaded = await read(turn);
      problem.value = t(!loaded ? "contractPolicy.problem.notRead"
        : current.value?.choices.length === 0 ? "contractPolicy.problem.closed" : "contractPolicy.problem.changed");
    } else {
      problem.value = t(response.status === 403 ? "sla.problem.notAllowed" : "sla.problem.failed");
    }
  } catch {
    problem.value = t("sla.problem.failed");
  } finally {
    if (turn === opened) busy.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    :title="t('contractPolicy.title')"
    :text="where"
    icon="edit"
    :locked="busy"
    data-testid="policy-dialog"
  >
    <fieldset
      :disabled="busy"
      class="flex min-w-0 flex-col gap-4"
    >
      <NotSaved
        v-if="problem"
        :title="t('sla.problem.title')"
        :text="problem"
      />
      <p
        v-if="!current && !problem"
        class="text-ink-muted"
      >
        {{ t("contractPolicy.reading") }}
      </p>
      <p
        v-if="current?.archived"
        class="wrap-anywhere"
      >
        {{ t("contractPolicy.archived", { name: current.name }) }}
      </p>
      <fieldset
        v-if="current?.choices.length"
        class="flex min-w-0 flex-col gap-2"
      >
        <legend class="sr-only">
          {{ t("contractPolicy.title") }}
        </legend>
        <label
          v-for="one in current.choices"
          :key="one.id"
          :class="['flex cursor-pointer items-start gap-3 rounded-lg border p-3 wrap-anywhere',
                   chosen === one.id ? 'border-accent bg-accent-soft' : 'border-fv-line']"
        >
          <input
            v-model="chosen"
            type="radio"
            name="sla-policy"
            class="mt-1"
            :value="one.id"
          >
          <span class="min-w-0">
            <span class="block font-semibold text-ink-strong"><bdi>{{ one.name }}</bdi></span>
            <span class="block text-sm text-ink-muted">{{ critical(one) }}</span>
          </span>
        </label>
      </fieldset>
      <div v-if="current?.choices.length">
        <label
          for="policy-reason"
          class="field-label"
        >{{ t("sla.reason") }}</label>
        <textarea
          id="policy-reason"
          v-model="reason"
          class="field w-full"
          rows="2"
          maxlength="2000"
          required
        />
      </div>
      <div class="rounded-lg bg-brand-wash p-3 text-sm">
        <p class="font-semibold text-ink-strong">
          {{ t("sla.next.title") }}
        </p>
        <p>{{ t("contractPolicy.next") }}</p>
      </div>
    </fieldset>

    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t("sla.cancel") }}
      </button>
      <SaveButton
        primary
        :disabled="busy || !changedChoice"
        @click="save"
      >
        {{ t("sla.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
