<script setup lang="ts">
// "Add a version" and "Change version" (SYS-1). When someone else saved first (409), nothing is stored: the window
// shows who it was and what they saved, keeps what this person changed, and "Save again" saves on top of theirs.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { longDate } from "@/clients/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { today, type ProductVersions, type Release, type State } from "./releases";

interface Form {
  number: string;
  released_on: string;
  note: string;
  state: State;
  fault: string;
  fixed_in_id: string;
}

const STATES: State[] = ["normal", "known_fault", "unsupported"];
// Why it was refused (app/desk/releases.py).
const REASONS: Record<string, TextKey> = {
  "not a version number": "versions.badNumber",
  "number is used": "versions.numberUsed",
  "after today": "versions.afterToday",
  "fault is needed": "versions.faultNeeded",
  "not a release to be fixed in": "versions.badFix",
  "product cannot have versions": "versions.cannotAdd",
  "release is used": "versions.used",
  "release is named as a fix": "versions.isAFix",
  "already added": "versions.alreadyAdded",
};

// `stale`: what the panel shows is no longer what is stored.
const emit = defineEmits<{ changed: [versions: ProductVersions]; stale: [] }>();
const session = useSession();

const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const product = ref<ProductVersions | null>(null);
const release = ref<Release | null>(null); // as last read; null: a new one
const newId = ref(""); // one for each version this window wants to add, so that a second press adds once
const form = ref<Form>({ number: "", released_on: "", note: "", state: "normal", fault: "", fixed_in_id: "" });
const busy = ref(false);
const problem = ref("");
const saver = ref<components["schemas"]["ChangedByOther"] | null>(null);
const valuesBy = ref<string | null>(null);
const changed = ref<(keyof Form)[]>([]);
const removing = ref(false); // the refused press was "Remove": there is nothing to "save again"
let opened = 0; // an answer that arrives after the window was opened again belongs to the earlier version

const formOf = (from: Release): Form => ({ number: from.number, released_on: from.released_on, note: from.note ?? "",
  state: from.state, fault: from.fault ?? "", fixed_in_id: from.fixed_in_id ?? "" });
const title = computed(() => (release.value
  ? t("versions.changeTitle", { number: release.value.number }) : t("versions.addTitle")));
const fixes = computed(() => [
  { value: "", label: t("versions.noFix") },
  ...(product.value?.releases ?? []).filter((one) => one.id !== release.value?.id)
    .map((one) => ({ value: one.id, label: one.number })),
]);

/** What they saved, in the words of the screen. */
function savedText(key: keyof Form): string {
  const now = release.value!;
  if (key === "released_on") return longDate(now.released_on);
  if (key === "state") return t(`versions.state.${now.state as State}`);
  if (key === "fixed_in_id") return product.value?.releases.find((one) => one.id === now.fixed_in_id)?.number ?? "";
  return formOf(now)[key];
}

function forget(): void {
  problem.value = "";
  saver.value = null;
  valuesBy.value = null;
  changed.value = [];
}

const again = computed(() => saver.value !== null && !removing.value);

async function open(of: ProductVersions, chosen?: Release): Promise<void> {
  opened += 1;
  product.value = of;
  release.value = chosen ?? null;
  newId.value = crypto.randomUUID();
  form.value = chosen ? formOf(chosen)
    : { number: "", released_on: "", note: "", state: "normal", fault: "", fixed_in_id: "" };
  busy.value = false;
  forget();
  await dialog.value?.open();
}

async function readAgain(turn: number): Promise<boolean> {
  const before = release.value;
  if (!before || !product.value) return false;
  const { data } = await api.GET("/api/desk/products/{product_id}/releases",
    { params: { path: { product_id: product.value.id } } });
  if (turn !== opened) return false;
  const now = data?.releases.find((one) => one.id === before.id);
  if (!data || !now) {
    problem.value = t(data ? "versions.gone" : "versions.failed");
    return false;
  }
  emit("changed", data);
  const kept = keepMine(formOf(before), formOf(now), form.value);
  product.value = data;
  release.value = now;
  form.value = kept.form;
  changed.value = kept.changed;
  // A typed fault or fix stays in sight: they belong to "known fault", whatever state was saved meanwhile.
  if (kept.form.state !== "known_fault" && (kept.form.fault !== (now.fault ?? "") || kept.form.fixed_in_id !== (now.fixed_in_id ?? ""))) {
    form.value.state = "known_fault";
    if (!changed.value.includes("state")) changed.value = [...changed.value, "state"];
  }
  return true;
}

type Answer = { data?: ProductVersions; error?: unknown; response: Response };

async function send(ask: () => Promise<Answer>, remove = false): Promise<void> {
  if (busy.value || session.savesBlocked) return;
  const turn = opened;
  busy.value = true;
  try {
    const { data, error, response } = await ask();
    if (data) {
      emit("changed", data);
      if (turn === opened) dialog.value?.close();
      return;
    }
    if (turn !== opened) return;
    forget();
    removing.value = remove;
    if (response.status === 409) {
      const before = release.value!.version;
      if (await readAgain(turn)) {
        saver.value = error as components["schemas"]["ChangedByOther"];
        valuesBy.value = savedValuesBy(saver.value, before, release.value!.version);
      }
    } else {
      const why = (error as { detail?: unknown } | undefined)?.detail;
      const known = typeof why === "string" ? REASONS[why] : undefined;
      problem.value = t(known ?? (response.status === 403 ? "versions.notAllowed"
        : response.status === 404 ? "versions.gone" : "versions.failed"));
      emit("stale");
    }
  } catch {
    if (turn === opened) {
      forget();
      problem.value = t("versions.failed");
    }
  } finally {
    if (turn === opened) busy.value = false;
  }
}

function save(): void {
  const typed = form.value;
  if (!typed.number.trim() || !typed.released_on || (typed.state === "known_fault" && !typed.fault.trim())) {
    forget();
    problem.value = t("versions.required");
    return;
  }
  const now = release.value;
  const { number, released_on, note } = typed;
  void send(() => (now
    ? api.PUT("/api/desk/releases/{release_id}", { params: { path: { release_id: now.id } },
      body: { ...typed, version: now.version } })
    : api.POST("/api/desk/products/{product_id}/releases", { params: { path: { product_id: product.value!.id } },
      body: { id: newId.value, number, released_on, note } })));
}

function remove(): void {
  const now = release.value!;
  void send(() => api.POST("/api/desk/releases/{release_id}/remove",
    { params: { path: { release_id: now.id } }, body: { version: now.version } }), true);
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="box"
    :title="title"
    :text="product ? product.name || product.code : ''"
    :locked="busy"
  >
    <form
      :id="`${id}-form`"
      data-testid="release-form"
      novalidate
      @submit.prevent="save"
    >
      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-4"
      >
        <ChangedByOther
          v-if="saver"
          :saved="saver"
          :marked="changed.length > 0"
        />
        <p
          v-if="saver && removing"
          class="text-sm"
        >
          {{ t("versions.notRemoved") }}
        </p>
        <NotSaved
          v-if="problem"
          :title="t('versions.notSaved')"
          :text="problem"
        />

        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              :for="`${id}-number`"
              class="field-label"
            >{{ t("versions.number") }} <span aria-hidden="true">*</span></label>
            <input
              :id="`${id}-number`"
              v-model="form.number"
              class="field"
              required
              maxlength="30"
              inputmode="decimal"
              autocomplete="off"
              :placeholder="t('versions.numberExample')"
            >
            <SavedValue
              v-if="changed.includes('number')"
              :by="valuesBy"
              :value="savedText('number')"
            />
          </div>
          <div>
            <label
              :for="`${id}-date`"
              class="field-label"
            >{{ t("versions.date") }} <span aria-hidden="true">*</span></label>
            <input
              :id="`${id}-date`"
              v-model="form.released_on"
              type="date"
              class="field"
              required
              :max="today()"
            >
            <SavedValue
              v-if="changed.includes('released_on')"
              :by="valuesBy"
              :value="savedText('released_on')"
            />
          </div>
        </div>

        <div>
          <label
            :for="`${id}-note`"
            class="field-label"
          >{{ t("versions.note") }}</label>
          <textarea
            :id="`${id}-note`"
            v-model="form.note"
            class="field"
            rows="2"
            maxlength="2000"
            :aria-describedby="`${id}-patients`"
          />
          <p
            :id="`${id}-patients`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("versions.noPatients") }}
          </p>
          <SavedValue
            v-if="changed.includes('note')"
            :by="valuesBy"
            :value="savedText('note')"
          />
        </div>

        <template v-if="release">
          <fieldset>
            <legend class="field-label">
              {{ t("versions.stateLabel") }}
            </legend>
            <div class="flex flex-wrap gap-x-5">
              <label
                v-for="state in STATES"
                :key="state"
                class="flex min-h-7 cursor-pointer items-center gap-2 max-md:min-h-11"
              >
                <input
                  v-model="form.state"
                  type="radio"
                  class="accent-accent"
                  :name="`${id}-state`"
                  :value="state"
                >
                {{ t(`versions.state.${state}`) }}
              </label>
            </div>
            <SavedValue
              v-if="changed.includes('state')"
              :by="valuesBy"
              :value="savedText('state')"
            />
          </fieldset>
          <template v-if="form.state === 'known_fault'">
            <div>
              <label
                :for="`${id}-fault`"
                class="field-label"
              >{{ t("versions.fault") }} <span aria-hidden="true">*</span></label>
              <input
                :id="`${id}-fault`"
                v-model="form.fault"
                class="field"
                required
                maxlength="500"
                :aria-describedby="`${id}-patients`"
              >
              <SavedValue
                v-if="changed.includes('fault')"
                :by="valuesBy"
                :value="savedText('fault')"
              />
            </div>
            <div>
              <label
                :for="`${id}-fixed`"
                class="field-label"
              >{{ t("versions.fixedIn") }}</label>
              <SelectField
                :id="`${id}-fixed`"
                v-model="form.fixed_in_id"
                name="fixed_in"
                :options="fixes"
              />
              <SavedValue
                v-if="changed.includes('fixed_in_id')"
                :by="valuesBy"
                :value="savedText('fixed_in_id')"
              />
            </div>
          </template>
        </template>
        <p
          v-else
          class="rounded-lg bg-brand-wash p-3 text-sm text-brand-ink"
        >
          {{ t("versions.becomesCurrent") }}
          <template v-if="product && product.installed_sites > product.unrecorded_sites">
            {{ t("versions.wouldBeBehind", { count: String(product.installed_sites - product.unrecorded_sites) }) }}
          </template>
        </p>
      </fieldset>
    </form>

    <template #buttons>
      <SaveButton
        v-if="release"
        class="mr-auto"
        :disabled="busy"
        @click="remove"
      >
        {{ t("versions.remove") }}
      </SaveButton>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ again ? t("conflict.discard") : t("versions.cancel") }}
      </button>
      <SaveButton
        type="submit"
        primary
        :form="`${id}-form`"
        :disabled="busy"
      >
        {{ again ? t("conflict.saveAgain") : release ? t("versions.save") : t("versions.addButton") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
