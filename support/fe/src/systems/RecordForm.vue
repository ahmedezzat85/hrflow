<script setup lang="ts">
// "Record a change" (SYS-3). The version is chosen from the product's releases, never typed. A correction names the
// record that was wrong and takes its date.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { longDate } from "@/clients/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { Kind, SiteOf, SystemHistory } from "./systems";

const KINDS: Kind[] = ["first_installation", "upgrade", "downgrade", "found_on_inspection", "settings_change", "correction"];
// Why it was refused (app/desk/recording.py).
const REASONS: Record<string, TextKey> = {
  "note is needed": "history.noteNeeded",
  "date is needed": "history.required",
  "upgrade is not higher": "history.notHigher",
  "downgrade is not lower": "history.notLower",
  "not an entry to correct": "history.noEntry",
  "not a version of the product": "systems.versionGone",
  "after today": "systems.afterToday",
  "already added": "history.alreadyAdded",
  "client is archived": "systems.clientArchived",
  "system is no longer in use": "systems.gone",
};

const props = defineProps<{ data: SystemHistory | null; site: SiteOf }>();
const emit = defineEmits<{ recorded: [now: SystemHistory]; stale: [] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const form = ref({ kind: "upgrade" as Kind, release_id: "", happened_on: "", note: "", corrects_id: "" });
const newId = ref(""); // one for each record this window wants to add, so that a second press records once
const busy = ref(false);
const problem = ref("");
let opened = 0;

const wrong = computed(() => props.data?.entries.find((one) => one.id === form.value.corrects_id));
const correction = computed(() => form.value.kind === "correction");
const withVersion = computed(() => (correction.value ? !wrong.value?.of_settings : form.value.kind !== "settings_change"));
const noteNeeded = computed(() => ["found_on_inspection", "settings_change", "correction"].includes(form.value.kind));
const entries = computed(() => [
  { value: "", label: t("systems.choose") },
  ...(props.data?.entries ?? []).filter((one) => !one.corrected).map((one) => ({
    value: one.id,
    label: [longDate(one.on), `${t(`history.kind.${one.kind as "upgrade"}`)} ${one.number ?? ""}`.trim(), one.by]
      .filter(Boolean).join(" · "),
  })),
]);
const releases = computed(() => [
  { value: "", label: t("systems.choose") },
  ...(props.data?.releases ?? []).map((one) => ({
    value: one.id,
    label: [
      one.current ? t("systems.currentNumber", { number: one.number }) : one.number,
      one.state === "normal" ? "" : t(`versions.state.${one.state}`),
    ].filter(Boolean).join(" · "),
  })),
]);
/** The version "runs now" shows after saving, when this surely changes it: a record not older than any other. */
const after = computed(() => {
  const chosen = props.data?.releases.find((one) => one.id === form.value.release_id);
  const newest = props.data?.entries.find((one) => !one.corrected && one.number);
  if (!chosen || !withVersion.value) return null;
  if (correction.value) return wrong.value && wrong.value.id === newest?.id ? chosen.number : null;
  return form.value.happened_on && (!newest || form.value.happened_on >= newest.on) ? chosen.number : null;
});

watch(() => props.data, () => {
  if (form.value.corrects_id && (!wrong.value || wrong.value.corrected)) form.value.corrects_id = "";
  if (form.value.release_id && !props.data?.releases.some((one) => one.id === form.value.release_id)) form.value.release_id = "";
});

async function open(of: SystemHistory): Promise<void> {
  opened += 1;
  newId.value = crypto.randomUUID();
  form.value = { kind: of.number ? "upgrade" : "found_on_inspection", release_id: "", happened_on: of.today, note: "",
    corrects_id: "" };
  busy.value = false;
  problem.value = "";
  await dialog.value?.open();
}

async function save(): Promise<void> {
  if (busy.value || session.savesBlocked || !props.data) return;
  const typed = form.value;
  if ((withVersion.value && !typed.release_id) || (correction.value ? !typed.corrects_id : !typed.happened_on)) {
    problem.value = t("history.required");
    return;
  }
  if (noteNeeded.value && !typed.note.trim()) {
    problem.value = t("history.noteNeeded");
    return;
  }
  const turn = opened;
  busy.value = true;
  problem.value = "";
  try {
    const { data, error, response } = await api.POST("/api/desk/systems/{system_id}/records", {
      params: { path: { system_id: props.data.id } },
      body: { id: newId.value, kind: typed.kind, note: typed.note,
        release_id: withVersion.value ? typed.release_id : "",
        happened_on: correction.value ? null : typed.happened_on,
        corrects_id: correction.value ? typed.corrects_id : "" },
    });
    if (data) {
      if (turn === opened) dialog.value?.close();
      emit("recorded", data);
      return;
    }
    if (turn !== opened) return;
    const why = (error as { detail?: unknown } | undefined)?.detail;
    const known = typeof why === "string" ? REASONS[why] : undefined;
    problem.value = t(known ?? (response.status === 403 ? "systems.notAllowed"
      : response.status === 404 ? "systems.gone" : "systems.failed"));
    emit("stale");
  } catch {
    if (turn === opened) problem.value = t("systems.failed");
  } finally {
    if (turn === opened) busy.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('history.record')"
    :text="[site.clientName, site.name, data?.product_name].filter(Boolean).join(' · ')"
    :locked="busy"
  >
    <form
      :id="`${id}-form`"
      data-testid="record-form"
      novalidate
      @submit.prevent="save"
    >
      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-4"
      >
        <NotSaved
          v-if="problem"
          :title="t('systems.notSaved')"
          :text="problem"
        />
        <fieldset>
          <legend class="field-label">
            {{ t("history.what") }}
          </legend>
          <div class="flex flex-wrap gap-x-5">
            <label
              v-for="kind in KINDS"
              :key="kind"
              class="flex min-h-7 cursor-pointer items-center gap-2 max-md:min-h-11"
            >
              <input
                v-model="form.kind"
                type="radio"
                class="accent-accent"
                :name="`${id}-kind`"
                :value="kind"
              >
              {{ t(`history.kind.${kind}`) }}
            </label>
          </div>
        </fieldset>
        <div v-if="correction">
          <label
            :for="`${id}-wrong`"
            class="field-label"
          >{{ t("history.which") }} <span aria-hidden="true">*</span></label>
          <SelectField
            :id="`${id}-wrong`"
            v-model="form.corrects_id"
            name="corrects"
            required
            :options="entries"
            :aria-describedby="`${id}-takes`"
          />
          <p
            :id="`${id}-takes`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("history.takesDate") }}
          </p>
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <div v-if="withVersion">
            <label
              :for="`${id}-version`"
              class="field-label"
            >{{ t("history.version") }} <span aria-hidden="true">*</span></label>
            <SelectField
              :id="`${id}-version`"
              v-model="form.release_id"
              name="version"
              required
              :options="releases"
            />
          </div>
          <div v-if="!correction">
            <label
              :for="`${id}-date`"
              class="field-label"
            >{{ t("history.date") }} <span aria-hidden="true">*</span></label>
            <input
              :id="`${id}-date`"
              v-model="form.happened_on"
              type="date"
              class="field"
              required
              :max="data?.today"
            >
          </div>
        </div>
        <div>
          <label
            :for="`${id}-note`"
            class="field-label"
          >{{ t("history.note") }} <span
            v-if="noteNeeded"
            aria-hidden="true"
          >*</span></label>
          <textarea
            :id="`${id}-note`"
            v-model="form.note"
            class="field"
            rows="3"
            maxlength="2000"
            :required="noteNeeded"
            :aria-describedby="`${id}-patients`"
          />
          <p
            :id="`${id}-patients`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("versions.noPatients") }}
          </p>
        </div>
        <p
          v-if="after"
          class="rounded-lg bg-brand-wash p-3 text-sm text-brand-ink"
          data-testid="after-saving"
        >
          {{ t("history.after", { now: data?.number ?? t("systems.notRecorded"), after }) }}
        </p>
      </fieldset>
    </form>

    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t("versions.cancel") }}
      </button>
      <SaveButton
        type="submit"
        primary
        :form="`${id}-form`"
        :disabled="busy"
      >
        {{ t("history.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
