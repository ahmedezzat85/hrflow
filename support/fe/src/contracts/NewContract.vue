<script setup lang="ts">
// The new contract form (CON-1d), in a window over the list: the client, then sites and products. Prices, dates, the
// check and saving follow in the next part; until then nothing in the app opens this window. What opens it must
// show only with "contracts.agreement.write".
import { computed, ref } from "vue";

import ClientPicker from "@/clients/ClientPicker.vue";
import type { ClientPage } from "@/clients/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";

import { billedDefault, draftLines, MOST_LINES, newDraft, type Draft, type DraftLine } from "./newContract";
import NewContractProducts from "./NewContractProducts.vue";

const emit = defineEmits<{
  next: [chosen: { client_id: string; lines: DraftLine[]; billed_to_id: string | null; start_date: string; end_date: string }];
}>();

const STEPS = ["client", "products", "prices", "dates", "check"] as const;
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const picker = ref<InstanceType<typeof ClientPicker> | null>(null);
const products = ref<InstanceType<typeof NewContractProducts> | null>(null);
const step = ref<1 | 2>(1);
let visit = 0; // which time step 2 is shown: a late answer of an earlier one hands nothing on
const draft = ref<Draft>(newDraft());
const page = ref<ClientPage | null>(null); // the client as step 2 last read it
const missing = ref(""); // why "Next" did not go on

const subtitle = computed(() => t("newContract.step", { step: String(step.value) }));

function back(): void {
  visit += 1;
  step.value = 1;
  page.value = null;
  missing.value = "";
}

async function open(): Promise<void> {
  visit += 1;
  step.value = 1;
  draft.value = newDraft();
  page.value = null;
  missing.value = "";
  await dialog.value?.open();
}
defineExpose({ open });

function choose(client: Draft["client"]): void {
  if (client?.id !== draft.value.client?.id) {
    draft.value = { ...draft.value, ticked: [], seen: {}, bought: "direct", distributor: null };
    page.value = null;
  }
  draft.value.client = client;
  missing.value = "";
}

async function next(): Promise<void> {
  missing.value = "";
  const client = draft.value.client;
  if (step.value === 1) {
    if (!client || client.archived) missing.value = t("newContract.needClient");
    // A phone or contact name typed for a client just added is saved first.
    else if ((await picker.value?.finish()) ?? true) step.value = 2;
    return;
  }
  if (!page.value || page.value.archived_at) return;
  // The client and the cover are read once more: what was ticked may no longer stand.
  const mine = visit;
  if (!await products.value?.load() || mine !== visit || !page.value) return;
  const lines = draftLines(draft.value, page.value);
  if (lines.length > MOST_LINES) {
    missing.value = t("newContract.tooMany", { most: String(MOST_LINES), count: String(lines.length) });
    return;
  }
  if (lines.some((line) => line.bought === "distributor"
    && (!line.distributor_id || line.distributor_id === page.value!.id))) {
    missing.value = t("newContract.needDistributor");
    return;
  }
  emit("next", { client_id: page.value.id, lines, billed_to_id: billedDefault(draft.value, page.value),
    start_date: draft.value.startsOn, end_date: draft.value.endsOn });
}
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('newContract.title')"
    :text="subtitle"
  >
    <div data-testid="new-contract">
      <ol
        class="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm"
        :aria-label="t('newContract.steps')"
      >
        <li
          v-for="(name, n) in STEPS"
          :key="name"
          :aria-current="n + 1 === step ? 'step' : undefined"
          :class="['flex items-center gap-1.5', n + 1 === step ? 'font-semibold text-accent-text' : 'text-ink-muted']"
        >
          <span
            aria-hidden="true"
            :class="['flex size-6 items-center justify-center rounded-full border',
                     n + 1 === step ? 'border-accent bg-accent text-on-accent' : 'border-fv-line']"
          >
            <AppIcon
              v-if="n + 1 < step"
              name="check"
            />
            <template v-else>{{ n + 1 }}</template>
          </span>
          <span :class="n + 1 === step ? '' : 'max-sm:sr-only'">{{ t(`newContract.stepName.${name}`) }}</span>
        </li>
      </ol>

      <div>
        <div v-show="step === 1">
          <h3 class="mb-2 font-semibold text-ink-strong">
            {{ t("newContract.who") }}
          </h3>
          <ClientPicker
            ref="picker"
            :client="draft.client"
            can-add
            no-site
            @update:client="choose"
          />
        </div>
        <NewContractProducts
          v-if="step === 2"
          ref="products"
          v-model:draft="draft"
          v-model:page="page"
        />
      </div>

      <p
        v-if="missing"
        role="alert"
        class="mt-3 text-sm text-fv-area-danger-ink"
      >
        {{ missing }}
      </p>
    </div>

    <template #buttons>
      <button
        v-if="step > 1"
        type="button"
        class="btn btn-outline mr-auto"
        @click="back"
      >
        {{ t("newContract.back") }}
      </button>
      <button
        type="button"
        class="btn btn-link"
        @click="dialog?.close()"
      >
        {{ t("newContract.cancel") }}
      </button>
      <button
        type="button"
        class="btn btn-fill"
        :disabled="step === 2 && (!page || !!page.archived_at)"
        @click="next"
      >
        {{ t(step === 1 ? "newContract.nextProducts" : "newContract.nextPrices") }}
      </button>
    </template>
  </AppDialog>
</template>
