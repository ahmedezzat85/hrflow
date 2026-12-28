<script setup lang="ts">
// "Support settings" of one product (CLI-4). When someone else saved first (409), nothing is stored: the window shows
// who it was and what they saved, keeps what this person changed, and "Save again" saves on top of the new version.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import ChangedByOther from "@/shared/conflict/ChangedByOther.vue";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SavedValue from "@/shared/conflict/SavedValue.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { nameOf, settingsOf, yesNo, type Product, type Settings } from "./product";

const props = defineProps<{ products: Product[]; read: () => Promise<boolean> }>();
const emit = defineEmits<{ saved: [] }>();

const dialog = ref<HTMLDialogElement | null>(null);
const product = ref<Product | null>(null); // as last read
const form = ref<Settings>({ supported: false, included: false, invoiceAs: "" });
const busy = ref(false);
const problem = ref(""); // why it was not saved, when nobody else saved first
const saver = ref<components["schemas"]["ChangedByOther"] | null>(null); // who saved first
const valuesBy = ref<string | null>(null); // whose values those are, when that is certain
const changed = ref<(keyof Settings)[]>([]); // the settings they changed
let opened = 0; // an answer that arrives after the window was opened again belongs to the earlier product

const archived = computed(() => (product.value?.invoice_as?.archived ? product.value.invoice_as : null));
const others = computed(() => props.products.filter((p) => p.id !== product.value?.id));
const archivedChosen = computed(() => archived.value !== null && form.value.invoiceAs === archived.value.id);
const checks = computed(() => [
  { key: "supported", label: t("products.supported"), hint: t("products.supportedHint"),
    now: yesNo(product.value?.is_supported ?? false) },
  { key: "included", label: t("products.included"), hint: t("products.includedHint"),
    now: yesNo(product.value?.included_in_subscription ?? false) },
] as const);
const invoiceAsNow = computed(() => {
  const now = product.value?.invoice_as;
  return !now ? t("products.itself") : now.archived ? t("products.archivedChoice", { name: nameOf(now) }) : nameOf(now);
});

function open(chosen: Product): void {
  opened += 1;
  product.value = chosen;
  form.value = settingsOf(chosen);
  busy.value = false;
  forget();
  dialog.value?.showModal();
}

function close(): void {
  dialog.value?.close();
}

function forget(): void {
  problem.value = "";
  saver.value = null;
  valuesBy.value = null;
  changed.value = [];
}

/** Reads the product again and keeps what this person changed. Says why when that is not possible. */
async function readAgain(turn: number): Promise<boolean> {
  const before = product.value;
  const loaded = await props.read();
  if (turn !== opened || !before) return false;
  await nextTick(); // the list arrives as a prop
  const now = props.products.find((p) => p.id === before.id);
  if (!loaded || !now) {
    problem.value = t(loaded ? "products.gone" : "products.failed");
    return false;
  }
  const kept = keepMine(settingsOf(before), settingsOf(now), form.value);
  product.value = now;
  form.value = kept.form;
  changed.value = kept.changed;
  const choice = kept.form.invoiceAs;
  if (choice && choice !== now.invoice_as?.id && !props.products.some((p) => p.id === choice)) {
    form.value.invoiceAs = now.invoice_as?.id ?? "";
    problem.value = t("products.choiceGone");
  }
  return true;
}

async function save(): Promise<void> {
  if (!product.value || busy.value) return;
  const turn = opened;
  busy.value = true;
  try {
    const { response, error } = await api.PUT("/api/products/{product_id}/settings", {
      params: { path: { product_id: product.value.id } },
      body: {
        is_supported: form.value.supported,
        included_in_subscription: form.value.included,
        invoice_as_product_id: form.value.invoiceAs || null,
        version: product.value.version,
      },
    });
    if (response.ok) {
      emit("saved");
      if (turn === opened) close();
      return;
    }
    if (turn !== opened) return;
    forget();
    if (response.status === 409) {
      const before = product.value.version;
      if (await readAgain(turn)) {
        saver.value = error as components["schemas"]["ChangedByOther"];
        valuesBy.value = savedValuesBy(saver.value, before, product.value.version);
      }
    } else if (response.status === 422) {
      if (await readAgain(turn)) problem.value = t("products.choiceGone");
    } else if (response.status === 404) {
      problem.value = t("products.gone");
      await props.read();
    } else {
      problem.value = t(response.status === 403 ? "products.notAllowed" : "products.failed");
    }
  } catch {
    if (turn === opened) {
      forget();
      problem.value = t("products.failed");
    }
  } finally {
    if (turn === opened) busy.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <dialog
    ref="dialog"
    aria-labelledby="product-settings-title"
    aria-describedby="product-settings-name"
    data-testid="product-settings"
    class="m-auto max-h-[calc(100dvh-2rem)] w-[36rem] max-w-[calc(100vw-2rem)] overflow-y-auto rounded-xl border border-border bg-surface p-0 text-text shadow-lg backdrop:bg-fv-scrim"
  >
    <form
      v-if="product"
      @submit.prevent="save"
    >
      <div class="flex items-start gap-3 border-b border-border p-5">
        <span
          aria-hidden="true"
          class="grid size-10 shrink-0 place-items-center rounded-lg bg-fv-area-ochre-bg text-fv-area-ochre-ink"
        >
          <AppIcon name="box" />
        </span>
        <div class="min-w-0 grow">
          <h2
            id="product-settings-title"
            class="text-lg font-semibold text-ink-strong"
          >
            {{ t("products.dialogTitle") }}
          </h2>
          <p
            id="product-settings-name"
            class="text-sm text-text-muted wrap-anywhere"
          >
            {{ nameOf(product) }}
          </p>
        </div>
        <button
          type="button"
          class="grid size-8 shrink-0 place-items-center rounded-lg text-text-muted hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          :aria-label="t('products.close')"
          @click="close"
        >
          <AppIcon name="close" />
        </button>
      </div>

      <fieldset
        :disabled="busy"
        class="flex min-w-0 flex-col gap-5 p-5"
      >
        <ChangedByOther
          v-if="saver"
          :saved="saver"
          :marked="changed.length > 0"
        />
        <NotSaved
          v-if="problem"
          :title="t('products.notSavedTitle')"
          :text="problem"
        />

        <div
          v-for="check in checks"
          :key="check.key"
        >
          <label class="flex items-start gap-3">
            <input
              v-model="form[check.key]"
              type="checkbox"
              :aria-describedby="`${check.key}-hint ${check.key}-now`"
              class="mt-1 size-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
            <span>
              <span class="block font-semibold text-ink-strong">{{ check.label }}</span>
              <span
                :id="`${check.key}-hint`"
                aria-hidden="true"
                class="block text-sm text-text-muted"
              >{{ check.hint }}</span>
            </span>
          </label>
          <SavedValue
            v-if="changed.includes(check.key)"
            :id="`${check.key}-now`"
            class="ml-7"
            :by="valuesBy"
            :value="check.now"
          />
        </div>

        <div>
          <label
            for="invoice-as"
            class="mb-1 block text-sm font-semibold text-ink-strong"
          >
            {{ t("products.invoiceAs") }}
            <span class="ml-1 text-xs font-normal text-text-muted">{{ t("products.optional") }}</span>
          </label>
          <select
            id="invoice-as"
            v-model="form.invoiceAs"
            aria-describedby="invoice-as-warning invoice-as-now"
            class="w-full rounded-lg border border-field-outline bg-surface px-3 py-2 text-text focus-visible:outline-2 focus-visible:outline-accent"
          >
            <option value="">
              {{ t("products.itself") }}
            </option>
            <option
              v-if="archived"
              :value="archived.id"
              disabled
            >
              {{ t("products.archivedChoice", { name: nameOf(archived) }) }}
            </option>
            <option
              v-for="other in others"
              :key="other.id"
              :value="other.id"
            >
              {{ nameOf(other) }}
            </option>
          </select>
          <p
            v-if="archivedChosen"
            id="invoice-as-warning"
            class="mt-1 text-sm text-fv-area-ochre-ink"
          >
            {{ t("products.archivedWarning") }}
          </p>
          <SavedValue
            v-if="changed.includes('invoiceAs')"
            id="invoice-as-now"
            :by="valuesBy"
            :value="invoiceAsNow"
          />
        </div>
      </fieldset>

      <div class="flex justify-end gap-2 border-t border-border px-5 py-4">
        <button
          type="button"
          class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          @click="close"
        >
          {{ saver ? t("conflict.discard") : t("products.cancel") }}
        </button>
        <SaveButton
          type="submit"
          primary
          :disabled="busy"
        >
          {{ saver ? t("conflict.saveAgain") : t("products.save") }}
        </SaveButton>
      </div>
    </form>
  </dialog>
</template>
