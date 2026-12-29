<script setup lang="ts">
// "Edit deal": who follows it, and when. The two-editors warning is that of the client forms (D-086).
import { computed, ref, shallowRef, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { dateText, type ContractPage } from "./contract";
import { refusedText, sent, type SavedByOther } from "./dealSteps";

const props = defineProps<{ contract: ContractPage; refresh: () => Promise<ContractPage | null> }>();

const emit = defineEmits<{ unread: [] }>(); // saved, but the page could not be read again

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const valuesOf = (c: ContractPage) => ({ owner_id: c.owner_id ?? "", follow_up_on: c.follow_up_on ?? "" });
const base = shallowRef(props.contract); // what the form started from: its version is what is sent
const form = ref(valuesOf(props.contract));
const people = ref<{ id: string; name: string }[]>([]);
const busy = ref(false);
const problem = ref("");
const other = shallowRef<SavedByOther | null>(null);
const valuesBy = ref<string | null>(null);
const changed = shallowRef<("owner_id" | "follow_up_on")[]>([]);
let opening = 0;

const stopped = computed(() => base.value.status !== "proposed" || props.contract.status !== "proposed");
// Someone who has left stays the owner of their deals, so they stay in the list.
const owners = computed(() => {
  const known = people.value.map((person) => ({ value: person.id, label: person.name }));
  const { owner_id: owner, owner_name: name } = base.value;
  if (owner && !known.some((one) => one.value === owner)) {
    known.push({ value: owner, label: name ?? t("contractPage.unknownName") });
  }
  return known;
});
const ownerSaved = computed(() => base.value.owner_name ?? "");
const dateSaved = computed(() => (base.value.follow_up_on ? dateText(base.value.follow_up_on, "long") : ""));

async function open(): Promise<void> {
  const mine = ++opening;
  base.value = props.contract;
  form.value = valuesOf(props.contract);
  problem.value = "";
  other.value = null;
  changed.value = [];
  busy.value = false;
  await dialog.value?.open();
  const { data } = await api.GET("/api/agreements/owners").catch(() => ({ data: undefined }));
  if (mine !== opening) return;
  if (data) people.value = data.people;
  else problem.value = t("dealStep.ownersFailed");
}

async function submit(): Promise<void> {
  if (busy.value || stopped.value || session.savesBlocked) return;
  problem.value = "";
  other.value = null;
  changed.value = [];
  const typed = { ...form.value };
  if (!typed.owner_id || !typed.follow_up_on) {
    problem.value = t("dealStep.ownerNeeded");
    return;
  }
  const mine = opening;
  const from = base.value;
  busy.value = true;
  const done = await sent(api.PUT("/api/agreements/{agreement_id}/follow-up", {
    params: { path: { agreement_id: from.id } }, body: { version: from.version, ...typed } }));
  const now = await props.refresh();
  if (mine !== opening) return;
  busy.value = false;
  if ("ok" in done) {
    dialog.value?.close();
    if (!now) emit("unread");
  } else if ("refused" in done) {
    // The form keeps the version it started from: a change made meanwhile is met as a conflict at the next save.
    problem.value = refusedText(done.refused, from);
  } else if ("problem" in done || !now) {
    problem.value = "problem" in done ? done.problem : t("dealStep.failed");
  } else {
    const kept = keepMine(valuesOf(from), valuesOf(now), form.value);
    form.value = kept.form;
    changed.value = kept.changed;
    valuesBy.value = savedValuesBy(done.other, from.version, now.version);
    other.value = done.other;
    base.value = now;
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('dealStep.edit.title')"
    :text="`${contract.number} · ${contract.client_name}`"
    @closed="opening += 1"
  >
    <form
      :id="`${id}-form`"
      data-testid="follow-up-form"
      class="grid gap-4"
      @submit.prevent="submit"
    >
      <ChangedByOther
        v-if="other"
        :saved="other"
        :marked="changed.length > 0"
      />
      <NotSaved
        v-if="problem || stopped"
        :title="t('dealStep.notSaved')"
        :text="problem || t('dealStep.statusChanged')"
      />
      <div class="grid gap-4 sm:grid-cols-2">
        <div class="min-w-0">
          <label
            :for="`${id}-owner`"
            class="field-label"
          >{{ t("contractPage.owner") }}</label>
          <SelectField
            :id="`${id}-owner`"
            v-model="form.owner_id"
            :options="owners"
            :placeholder="t('contractPage.notChosen')"
          />
          <SavedValue
            v-if="changed.includes('owner_id')"
            :by="valuesBy"
            :value="ownerSaved"
          />
        </div>
        <div class="min-w-0">
          <label
            :for="`${id}-follow`"
            class="field-label"
          >{{ t("contractPage.followUp") }}</label>
          <input
            :id="`${id}-follow`"
            v-model="form.follow_up_on"
            type="date"
            required
            class="field"
          >
          <SavedValue
            v-if="changed.includes('follow_up_on')"
            :by="valuesBy"
            :value="dateSaved"
          />
        </div>
      </div>
    </form>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ other ? t("conflict.discard") : t("client.cancel") }}
      </button>
      <SaveButton
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy || stopped"
      >
        {{ other ? t("conflict.saveAgain") : t("dealStep.edit.button") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
