<script setup lang="ts">
// What a distributor was billed and has not paid (BIL-3b, CLI-5). Only for who sees contracts, and only once Finance
// has told of an invoice to them: nothing is shown where nothing is known.
import { computed, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { moneyText } from "@/contracts/contract";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";

const props = defineProps<{ clientId: string }>();
const session = useSession();
const mayRead = computed(() => session.person?.permissions.has("contracts.agreement.read") ?? false);
const found = ref<components["schemas"]["PayerUnpaid"] | null>(null);
const failed = ref(false);

async function load(): Promise<void> {
  const id = props.clientId;
  found.value = null;
  failed.value = false;
  if (!mayRead.value) return;
  const { data } = await api.GET("/api/billing/payers/{client_id}/unpaid", { params: { path: { client_id: id } } })
    .catch(() => ({ data: undefined }));
  if (id !== props.clientId) return;
  found.value = data ?? null;
  failed.value = !data;
}
watch(() => props.clientId, load, { immediate: true });
</script>

<template>
  <p
    v-if="failed"
    class="mt-5 flex flex-wrap items-center gap-2 text-sm text-ink-muted"
  >
    {{ t("billing.unread") }}
    <button
      type="button"
      class="btn btn-link"
      @click="load"
    >
      {{ t("billing.retry") }}
    </button>
  </p>
  <section
    v-else-if="found?.known"
    class="mt-5 card p-4"
    aria-labelledby="distributor-unpaid"
  >
    <h3
      id="distributor-unpaid"
      class="card-title"
    >
      {{ t("distributors.unpaid") }}
    </h3>
    <p
      v-for="total in found.totals"
      :key="total.currency"
      class="text-2xl font-semibold text-ink-strong"
    >
      {{ moneyText(total.amount, total.currency) }}
    </p>
    <p
      v-if="!found.totals.length"
      class="text-ink-muted"
    >
      {{ t("billing.nothing") }}
    </p>
    <ul class="mt-2 divide-y divide-fv-line">
      <li
        v-for="row in found.rows"
        :key="row.request_id"
        class="flex flex-wrap justify-between gap-x-4 py-2"
      >
        <RouterLink
          :to="{ name: 'contracts-contract', params: { id: row.agreement_id } }"
          class="link min-w-0 wrap-anywhere"
        >
          <bdi>{{ t("distributors.unpaidFor", { client: row.client_name, number: row.number,
                                                invoice: row.invoice_number }) }}</bdi>
        </RouterLink>
        <span>{{ moneyText(row.open, row.currency) }}</span>
      </li>
    </ul>
  </section>
</template>
