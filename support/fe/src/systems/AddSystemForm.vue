<script setup lang="ts">
// "Add a system" (SYS-2a). A version and a date start its history with "First installation"; without a date it starts
// with "Found on inspection" today. A product new to the client is added to its products, without cover.
import { computed, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { SiteOf, SiteSystems } from "./systems";

const UNKNOWN = "unknown"; // "I do not know yet"
// Why it was refused (app/desk/systems.py).
const REASONS: Record<string, TextKey> = {
  "product cannot be chosen": "systems.cannotChoose",
  "not a version of the product": "systems.versionGone",
  "after today": "systems.afterToday",
  "already added": "systems.alreadyAdded",
  "client is archived": "systems.clientArchived",
};

// What the panel shows now: after a refusal it is read again, and the choices follow.
const props = defineProps<{ data: SiteSystems | null }>();
const emit = defineEmits<{ changed: [siteId: string, now: SiteSystems]; stale: [] }>();

const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const site = ref<SiteOf | null>(null);
const form = ref({ product_id: "", release: "", installed_on: "", name: "" });
const newId = ref(""); // one for each system this window wants to add, so that a second press adds once
const busy = ref(false);
const problem = ref("");
let opened = 0;

const mayAddProduct = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const products = computed(() => [
  { value: "", label: t("systems.choose") },
  ...(props.data?.products ?? []).map((one) => ({
    value: one.id,
    label: one.at_site ? one.name : t("systems.newToClient", { name: one.name }),
    disabled: !one.at_site && !mayAddProduct.value,
  })),
]);
const chosen = computed(() => props.data?.products.find((one) => one.id === form.value.product_id));
const releases = computed(() => [
  { value: "", label: t("systems.choose") },
  ...(chosen.value?.releases ?? []).map((one) => ({
    value: one.id,
    label: one.current ? t("systems.currentNumber", { number: one.number }) : one.number,
  })),
  { value: UNKNOWN, label: t("systems.unknownVersion") },
]);
watch(() => form.value.product_id, () => {
  form.value.release = "";
});
// A choice that is not offered any more is dropped; what else was typed stays.
watch(() => props.data, () => {
  if (form.value.product_id && !chosen.value) form.value.product_id = "";
  if (form.value.release && !releases.value.some((one) => one.value === form.value.release)) form.value.release = "";
});

async function open(of: SiteOf): Promise<void> {
  opened += 1;
  site.value = of;
  newId.value = crypto.randomUUID();
  form.value = { product_id: "", release: "", installed_on: "", name: "" };
  busy.value = false;
  problem.value = "";
  await dialog.value?.open();
}

async function save(): Promise<void> {
  if (busy.value || session.savesBlocked) return;
  const typed = form.value;
  if (!typed.product_id || !typed.release) {
    problem.value = t("systems.required");
    return;
  }
  const turn = opened;
  const siteId = site.value!.id;
  busy.value = true;
  problem.value = "";
  try {
    const { data: now, error, response } = await api.POST("/api/desk/sites/{site_id}/systems", {
      params: { path: { site_id: siteId } },
      body: { id: newId.value, product_id: typed.product_id, name: typed.name,
        release_id: typed.release === UNKNOWN ? "" : typed.release, installed_on: typed.installed_on || null },
    });
    if (now) {
      emit("changed", siteId, now);
      if (turn === opened) dialog.value?.close();
      return;
    }
    if (turn !== opened) return;
    const why = (error as { detail?: unknown } | undefined)?.detail;
    const known = typeof why === "string" ? REASONS[why] : undefined;
    problem.value = t(known ?? (response.status === 403 ? "systems.notAllowed"
      : response.status === 404 ? "systems.siteGone" : "systems.failed"));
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
    icon="box"
    :title="t('systems.addTitle')"
    :text="site ? `${site.clientName} · ${site.name}` : ''"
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
        <NotSaved
          v-if="problem"
          :title="t('systems.notSaved')"
          :text="problem"
        />
        <div>
          <label
            :for="`${id}-product`"
            class="field-label"
          >{{ t("systems.product") }} <span aria-hidden="true">*</span></label>
          <SelectField
            :id="`${id}-product`"
            v-model="form.product_id"
            name="product"
            required
            :options="products"
          />
          <p
            v-if="!mayAddProduct && data?.products.some((one) => !one.at_site)"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("systems.onlyAtSite") }}
          </p>
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              :for="`${id}-version`"
              class="field-label"
            >{{ t("systems.version") }} <span aria-hidden="true">*</span></label>
            <SelectField
              :id="`${id}-version`"
              v-model="form.release"
              name="version"
              required
              :options="releases"
            />
          </div>
          <div>
            <label
              :for="`${id}-installed`"
              class="field-label"
            >{{ t("systems.installedOn") }}</label>
            <input
              :id="`${id}-installed`"
              v-model="form.installed_on"
              type="date"
              class="field"
              :max="data?.today"
              :aria-describedby="`${id}-history`"
            >
          </div>
        </div>
        <p
          :id="`${id}-history`"
          class="text-sm text-ink-muted"
        >
          {{ t(form.release === UNKNOWN ? "systems.noHistoryYet" : "systems.historyStarts") }}
        </p>
        <div>
          <label
            :for="`${id}-name`"
            class="field-label"
          >{{ t("systems.name") }}</label>
          <input
            :id="`${id}-name`"
            v-model="form.name"
            class="field"
            maxlength="100"
            autocomplete="off"
            :placeholder="t('systems.nameExample')"
            :aria-describedby="`${id}-patients`"
          >
          <p
            :id="`${id}-patients`"
            class="mt-1 text-sm text-ink-muted"
          >
            {{ t("versions.noPatients") }}
          </p>
        </div>
        <p class="rounded-lg bg-brand-wash p-3 text-sm text-brand-ink">
          {{ t("systems.noCover") }}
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
        {{ t("systems.addButton") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
