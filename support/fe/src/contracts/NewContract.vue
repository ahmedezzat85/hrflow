<script setup lang="ts">
// The new contract form (CON-1d), in a window over the list: the client, sites and products, prices, dates, and a
// check with "Save as a deal" or "Save as agreed". What opens it must show only with "contracts.agreement.write".
import { computed, nextTick, ref } from "vue";
import { useRouter } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";

import ClientPicker from "@/clients/ClientPicker.vue";
import type { ClientPage } from "@/clients/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { addToNew } from "./documents";
import { billedDefault, draftLines, MOST_LINES, newDraft, priced, purchase, type Draft, type DraftLine } from "./newContract";
import NewContractCheck from "./NewContractCheck.vue";
import NewContractDates from "./NewContractDates.vue";
import NewContractPrices from "./NewContractPrices.vue";
import NewContractProducts from "./NewContractProducts.vue";
import PdfPick from "./PdfPick.vue";

const emit = defineEmits<{
  next: [chosen: { client_id: string; lines: DraftLine[]; billed_to_id: string | null; start_date: string; end_date: string }];
}>();

const STEPS = ["client", "products", "prices", "dates", "check"] as const;
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const picker = ref<InstanceType<typeof ClientPicker> | null>(null);
const products = ref<InstanceType<typeof NewContractProducts> | null>(null);
const router = useRouter();
const session = useSession();
const step = ref(1);
const datesFit = ref(false); // step 4 has checked these dates and nothing stands in the way
const owner = ref("");
const followUp = ref("");
const asking = ref(false); // "Save as a deal" was pressed: who follows it, and when
const busy = ref(false);
const file = ref<File | null>(null); // the signed contract, sent after the contract is saved
const fileChecked = ref(false);
const sending = ref(false);
let visit = 0; // which time step 2 is shown: a late answer of an earlier one hands nothing on
// A save that got no answer may be stored: with nothing changed it is sent again exactly as it was.
let unanswered: { chosen: string; body: components["schemas"]["NewDeal"] } | null = null;
const draft = ref<Draft>(newDraft());
const page = ref<ClientPage | null>(null); // the client as step 2 last read it
const missing = ref(""); // why "Next" did not go on

const subtitle = computed(() => t("newContract.step", { step: String(step.value) }));

function back(): void {
  missing.value = "";
  if (asking.value) {
    asking.value = false;
    return;
  }
  visit += 1;
  // Step 2 reads the client again each time it is shown; from the steps after it, what it read is kept.
  if (step.value === 2) page.value = null;
  step.value -= 1;
}

async function open(): Promise<void> {
  visit += 1;
  step.value = 1;
  draft.value = newDraft();
  page.value = null;
  missing.value = owner.value = followUp.value = "";
  asking.value = busy.value = sending.value = fileChecked.value = false;
  file.value = null;
  unanswered = null;
  await dialog.value?.open();
}
defineExpose({ open });

function choose(client: Draft["client"]): void {
  if (client?.id !== draft.value.client?.id) {
    draft.value = { ...draft.value, ticked: [], seen: {}, bought: "direct", distributor: null, amounts: {},
      billedTo: null };
    page.value = null;
    file.value = null; // another client's contract must not get this one's file
    fileChecked.value = false;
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
  if (step.value === 3) {
    const { problem } = priced(draft.value);
    if (problem) missing.value = t(`newContract.price.${problem}`);
    else step.value = 4;
    return;
  }
  if (step.value === 4) {
    if (file.value && !fileChecked.value) missing.value = t("signedFile.needsCheckOrRemove");
    else step.value = 5;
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
  step.value = 3;
}

/** The billed-to field: what was chosen by hand while it is still one of the choices, else the default. */
const payers = computed(() => {
  const client = page.value;
  if (!client) return [];
  const found = new Map([[client.id, client.name]]);
  for (const key of draft.value.ticked) {
    const has = client.products.find((line) => `${line.site_id}|${line.product_id}` === key);
    const seller = has ? has.distributor : draft.value.bought === "distributor" ? draft.value.distributor : null;
    if (seller && !("archived" in seller && seller.archived)) found.set(seller.id, seller.name);
  }
  return [...found].map(([value, label]) => ({ value, label }));
});
const billedTo = computed(() => {
  if (!page.value) return null;
  const chosen = draft.value.billedTo;
  return payers.value.some((one) => one.value === chosen) ? chosen : billedDefault(draft.value, page.value);
});

const REFUSED: Record<string, () => string> = {
  "already covered": () => t("newContract.save.covered"),
  "payer cannot be chosen": () => t("newContract.save.payer"),
  "owner cannot be chosen": () => t("newContract.save.owner"),
  "owner and follow-up are needed": () => t("newContract.save.ownerNeeded"),
};

async function save(agreed: boolean): Promise<void> {
  if (busy.value || session.savesBlocked || !page.value) return;
  missing.value = "";
  if (!agreed && !(owner.value && followUp.value)) {
    missing.value = t("newContract.save.ownerNeeded");
    return;
  }
  const mine = visit;
  const sent = draft.value;
  const { total, amounts } = priced(sent);
  const billed_to_id = billedTo.value;
  const chosen = JSON.stringify([sent, billed_to_id, agreed, owner.value, followUp.value]);
  let body = unanswered?.chosen === chosen ? unanswered.body : null;
  const attach = fileChecked.value ? file.value : null;
  busy.value = true;
  let said = t("newContract.save.failed");
  /** Step 2 reads again, unticks what changed and says so. */
  const readAgain = () => {
    busy.value = asking.value = false;
    page.value = null;
    step.value = 2;
  };
  try {
    if (!body) {
      // A product the client had may be gone or changed by now; saved as it is, it would be added as a new purchase.
      const { data: now } = await api.GET("/api/clients/{client_id}",
        { params: { path: { client_id: sent.client!.id } } });
      if (mine !== visit) return;
      if (now && (now.archived_at || sent.ticked.some((key) => sent.seen[key] !== purchase(now, key)))) {
        readAgain();
        return;
      }
      if (now) {
        // `had`: the client's product as just read, or none. The server refuses if that changed by then.
        const lines = draftLines(sent, now).map((line, n) => {
          const has = now.products.find((one) => one.site_id === line.site_id && one.product_id === line.product_id);
          return { ...line, amount: amounts[n], had: { id: has?.id ?? null, version: has?.version ?? null } };
        });
        body = { id: sent.id, client_id: now.id, agreed, currency: sent.currency, pricing: sent.pricing, total,
          lines, billed_to_id, start_date: sent.startsOn, end_date: sent.endsOn,
          owner_id: agreed ? null : owner.value, follow_up_on: agreed ? null : followUp.value };
      }
    }
    if (body) {
      unanswered = { chosen, body };
      const { data, error, response } = await api.POST("/api/agreements", { body });
      if (mine !== visit) return;
      if (response.status < 500) unanswered = null;
      if (data) {
        if (attach) {
          sending.value = true;
          await addToNew(data.id, attach);
          if (mine !== visit) return; // closed meanwhile: the contract's page still says if the file is missing
        }
        busy.value = sending.value = false; // unlocked, so that it closes
        await nextTick();
        dialog.value?.close();
        await router.push({ name: "contracts-contract", params: { id: data.id } });
        return;
      }
      if (response.status === 422 && String(error?.detail) === "client products changed") {
        readAgain();
        return;
      }
      if (response.status === 422) said = REFUSED[String(error?.detail)]?.() ?? t("newContract.save.refused");
      // This id is already used with other contents: an earlier press was stored after all.
      else if (response.status === 409) said = t("newContract.save.changed");
      else if (response.status === 403) said = t("newContract.save.notAllowed");
    }
  } catch {
    // No answer: the same id is sent again, so pressing again cannot save it twice.
  }
  if (mine !== visit) return;
  busy.value = false;
  missing.value = said;
}
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="t('newContract.title')"
    :text="subtitle"
    :locked="busy"
    @closed="visit += 1"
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
        <NewContractPrices
          v-if="step === 3 && page"
          v-model:draft="draft"
          :page="page"
          :payers="payers"
          :billed-to="billedTo"
        />
        <NewContractDates
          v-if="step === 4"
          v-model:draft="draft"
          v-model:fit="datesFit"
          :page="page!"
        />
        <div
          v-if="step === 4"
          class="mt-6"
        >
          <h3 class="mb-2 font-semibold text-ink-strong">
            {{ t("signedFile.title") }}
          </h3>
          <PdfPick
            v-model:file="file"
            v-model:checked="fileChecked"
            :limit="t('signedFile.optional')"
            :check-note="t('signedFile.neededWithFile')"
            @problem="missing = $event"
          />
          <button
            v-if="file"
            type="button"
            class="link mt-3 font-semibold"
            @click="file = null; fileChecked = false; missing = ''"
          >
            {{ t("signedFile.remove") }}
          </button>
        </div>
        <NewContractCheck
          v-if="step === 5"
          v-model:owner="owner"
          v-model:follow-up="followUp"
          :draft="draft"
          :page="page!"
          :billed-name="payers.find((one) => one.value === billedTo)?.label ?? null"
          :asking="asking"
        />
        <p
          v-if="step === 5 && file"
          class="mt-4 text-sm wrap-anywhere"
        >
          {{ t("signedFile.title") }}: <bdi class="font-semibold">{{ file.name }}</bdi>
        </p>
        <p
          v-if="sending"
          role="status"
          class="mt-2 text-sm text-ink-muted"
        >
          {{ t("signedFile.sending") }}
        </p>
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
        :disabled="busy"
        type="button"
        class="btn btn-outline mr-auto"
        @click="back"
      >
        {{ t("newContract.back") }}
      </button>
      <button
        type="button"
        class="btn btn-link"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t("newContract.cancel") }}
      </button>
      <button
        v-if="step < 5"
        type="button"
        class="btn btn-fill"
        :disabled="(step === 2 && (!page || !!page.archived_at)) || (step === 4 && !datesFit)"
        @click="next"
      >
        {{ t(`newContract.nextButton.${step as 1 | 2 | 3 | 4}`) }}
      </button>
      <SaveButton
        v-else-if="asking"
        primary
        :disabled="busy"
        @click="save(false)"
      >
        {{ t("newContract.save.dealButton") }}
      </SaveButton>
      <template v-else>
        <SaveButton
          :disabled="busy"
          @click="asking = true"
        >
          {{ t("newContract.save.asDeal") }}
        </SaveButton>
        <SaveButton
          primary
          :disabled="busy || !billedTo || !draft.ticked.length || !priced(draft).shown"
          @click="save(true)"
        >
          {{ t("newContract.save.asAgreed") }}
        </SaveButton>
      </template>
    </template>
  </AppDialog>
</template>
