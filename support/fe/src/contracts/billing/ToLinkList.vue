<script setup lang="ts">
// Imported contracts whose invoice is already in HRFlow (BIL-3d): Finance is asked to link each, one at a time or all.
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";

import { t } from "@/i18n";
import { useSession } from "@/shared/session";

import { moneyText } from "../contract";
import type { Target } from "./billing";
import { askToLink, sendableNumber, type ToLink } from "./link";
import LinkInvoice from "./LinkInvoice.vue";

const props = defineProps<{ groups: ToLink[] }>();
// `asked`: one request is saved. `askedAll`: how many were sent, and how many could not be.
const emit = defineEmits<{ tried: []; asked: [target: Target]; askedAll: [sent: number, failed: number] }>();

const session = useSession();
const mayAsk = computed(() => session.person?.permissions.has("contracts.billing.request") ?? false);
const dialog = ref<InstanceType<typeof LinkInvoice> | null>(null);
const busy = ref(false);
const ready = computed(() => props.groups.filter((one) => sendableNumber(one.invoice_number) && !one.refusal));
// The same ids when "all" is pressed again after a lost answer. A refused group gets new ones: it is a new request.
const ids = new Map<string, string>();

async function askAll(): Promise<void> {
  if (busy.value || session.savesBlocked) return;
  busy.value = true;
  const contracts = new Map<string, ToLink[]>();
  for (const one of ready.value) contracts.set(one.agreement_id, [...(contracts.get(one.agreement_id) ?? []), one]);
  let done = 0;
  let failed = 0;
  for (const [agreementId, groups] of contracts) {
    const answer = await askToLink(agreementId, groups[0]!.version, groups.map((one) => {
      const key = one.line_ids.join();
      if (!ids.has(key)) ids.set(key, crypto.randomUUID());
      return { id: ids.get(key)!, invoice_number: one.invoice_number!.trim(), line_ids: one.line_ids };
    }));
    if ("ok" in answer) done += groups.length;
    else failed += groups.length;
  }
  ids.clear();
  busy.value = false;
  emit("tried");
  emit("askedAll", done, failed);
}
</script>

<template>
  <section
    class="card mb-4 p-4"
    aria-labelledby="to-link-heading"
    data-testid="to-link"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3
          id="to-link-heading"
          class="font-semibold text-ink-strong"
        >
          {{ t("billing.link.heading") }}
        </h3>
        <p class="text-sm text-ink-muted">
          {{ t("billing.link.text") }}
        </p>
      </div>
      <button
        v-if="mayAsk && ready.length > 1"
        type="button"
        class="btn btn-outline"
        :disabled="busy"
        @click="askAll"
      >
        {{ t("billing.link.all", { count: String(ready.length) }) }}
      </button>
    </div>
    <ul class="divide-y divide-fv-line">
      <li
        v-for="one in groups"
        :key="one.line_ids.join()"
        class="flex flex-wrap items-center justify-between gap-2 py-2"
      >
        <div class="min-w-0 wrap-anywhere">
          <p class="font-semibold text-ink-strong">
            <RouterLink
              :to="{ name: 'contracts-contract', params: { id: one.agreement_id } }"
              class="link"
            >
              <bdi>{{ one.client_name }}</bdi>
            </RouterLink>
            <span class="font-normal text-ink-muted"> · {{ one.number }}</span>
          </p>
          <p class="text-sm">
            <bdi>{{ one.invoice_number ? t("billing.link.invoice", { number: one.invoice_number })
              : t("billing.link.noNumber") }}</bdi>
            · <bdi>{{ t("contractPage.billedTo", { name: one.billed_to_name }) }}</bdi>
            <template v-if="one.total !== null">
              · {{ moneyText(one.total, one.currency) }}
            </template>
          </p>
          <p
            v-if="one.refusal"
            class="text-sm font-semibold text-danger"
            dir="auto"
          >
            {{ t("billing.link.refused", { reason: one.refusal.reason ?? "" }) }}
          </p>
        </div>
        <button
          v-if="mayAsk"
          type="button"
          class="btn btn-fill btn-row"
          :disabled="busy"
          :aria-label="t('billing.link.buttonFor', { number: one.number, client: one.client_name })"
          @click="dialog?.open(one)"
        >
          {{ t("billing.link.button") }}
        </button>
      </li>
    </ul>
    <LinkInvoice
      ref="dialog"
      @tried="emit('tried')"
      @asked="emit('asked', $event)"
    />
  </section>
</template>
