<script setup lang="ts">
// "Edit system" (SYS-2a): the name, and "No longer in use". The version changes only by a record in the history. When
// someone else saved first (409) nothing is stored: the window says who, and the next press saves on top of theirs.
import { computed, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { SiteOf, SiteSystems, System } from "./systems";

const emit = defineEmits<{
  changed: [siteId: string, now: SiteSystems];
  retired: [siteId: string, now: SiteSystems];
  stale: [];
}>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const site = ref<SiteOf | null>(null);
const system = ref<System | null>(null); // as last read
const name = ref("");
const busy = ref(false);
const problem = ref("");
const saver = ref<components["schemas"]["ChangedByOther"] | null>(null);
const theirs = ref<string | null>(null); // the name they saved, when it is not the one typed
const asking = ref(false); // "No longer in use" was pressed once: it cannot be taken back, so it asks
let opened = 0;

// Only the retiring is sent: a changed name would be lost, so it is saved or undone first.
const unsaved = computed(() => name.value !== (system.value?.name ?? ""));

function forget(): void {
  problem.value = "";
  saver.value = null;
  theirs.value = null;
}

async function open(of: SiteOf, chosen: System): Promise<void> {
  opened += 1;
  site.value = of;
  system.value = chosen;
  name.value = chosen.name ?? "";
  busy.value = false;
  asking.value = false;
  forget();
  await dialog.value?.open();
}

type Answer = { data?: SiteSystems; error?: unknown; response: Response };

async function readAgain(turn: number): Promise<boolean> {
  const { data } = await api.GET("/api/desk/sites/{site_id}/systems", { params: { path: { site_id: site.value!.id } } });
  if (turn !== opened) return false;
  const before = system.value!;
  const now = data?.systems.find((one) => one.id === before.id);
  if (!data || !now || now.no_longer_in_use_since) {
    problem.value = t(data ? "systems.gone" : "systems.failed");
    emit("stale");
    return false;
  }
  emit("changed", site.value!.id, data);
  if (name.value === (before.name ?? "")) name.value = now.name ?? ""; // untouched: take theirs
  theirs.value = name.value === (now.name ?? "") ? null : now.name ?? "";
  system.value = now;
  return true;
}

async function send(ask: () => Promise<Answer>, done: "changed" | "retired" = "changed"): Promise<void> {
  if (busy.value || session.savesBlocked) return;
  const turn = opened;
  const siteId = site.value!.id;
  busy.value = true;
  try {
    const { data, error, response } = await ask();
    if (data) {
      if (turn === opened) dialog.value?.close();
      if (done === "retired") emit("retired", siteId, data);
      else emit("changed", siteId, data);
      return;
    }
    if (turn !== opened) return;
    forget();
    asking.value = false;
    if (response.status === 409) {
      if (await readAgain(turn)) saver.value = error as components["schemas"]["ChangedByOther"];
    } else {
      problem.value = t(response.status === 403 ? "systems.notAllowed"
        : response.status === 404 ? "systems.gone" : "systems.failed");
      emit("stale");
    }
  } catch {
    if (turn === opened) {
      forget();
      problem.value = t("systems.failed");
    }
  } finally {
    if (turn === opened) busy.value = false;
  }
}

function save(): void {
  const now = system.value!;
  void send(() => api.PUT("/api/desk/systems/{system_id}",
    { params: { path: { system_id: now.id } }, body: { name: name.value, version: now.version } }));
}

function retire(): void {
  if (!asking.value) {
    asking.value = true;
    return;
  }
  const now = system.value!;
  void send(() => api.POST("/api/desk/systems/{system_id}/retire",
    { params: { path: { system_id: now.id } }, body: { version: now.version } }), "retired");
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('systems.editTitle')"
    :text="site && system ? `${site.name} · ${system.product_name}` : ''"
    :locked="busy"
  >
    <form
      :id="`${id}-form`"
      data-testid="system-form"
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
          :marked="theirs !== null"
        />
        <NotSaved
          v-if="problem"
          :title="t('systems.notSaved')"
          :text="problem"
        />
        <div>
          <label
            :for="`${id}-name`"
            class="field-label"
          >{{ t("systems.name") }}</label>
          <input
            :id="`${id}-name`"
            v-model="name"
            class="field"
            maxlength="100"
            autocomplete="off"
            :aria-describedby="`${id}-only`"
          >
          <SavedValue
            v-if="theirs !== null"
            :by="saver?.saved_by ?? null"
            :value="theirs"
          />
        </div>
        <p
          :id="`${id}-only`"
          class="text-sm text-ink-muted"
        >
          {{ t("systems.onlyName") }}
        </p>
        <p
          v-if="unsaved"
          :id="`${id}-unsaved`"
          class="text-sm text-ink-muted"
        >
          {{ t("systems.saveFirst") }}
        </p>
        <p
          v-if="asking && !unsaved"
          role="alert"
          class="rounded-lg bg-warning-soft p-3 text-sm"
        >
          {{ t("systems.retireQuestion") }}
        </p>
      </fieldset>
    </form>

    <template #buttons>
      <SaveButton
        class="mr-auto"
        :disabled="busy || unsaved"
        :aria-describedby="unsaved ? `${id}-unsaved` : undefined"
        @click="retire"
      >
        {{ t(asking && !unsaved ? "systems.retireYes" : "systems.retire") }}
      </SaveButton>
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
        {{ saver ? t("conflict.saveAgain") : t("versions.save") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
