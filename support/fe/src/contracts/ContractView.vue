<script setup lang="ts">
// One contract's page (CON-1c): its cover today, its terms, its lines by site and its history. It only shows.
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { dateText, moneyText, periodText, STATUS_CHIP, type ContractPage, type Status } from "./contract";
import ContractHistory from "./ContractHistory.vue";
import ContractLines from "./ContractLines.vue";
import CoverState from "./CoverState.vue";

const route = useRoute();
const session = useSession();
const contract = ref<ContractPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "error">("loading");
let asked = 0;

async function load(): Promise<void> {
  const mine = ++asked;
  const id = route.params.id as string;
  state.value = "loading";
  let data: ContractPage | undefined;
  let status = 0;
  try {
    const answer = await api.GET("/api/agreements/{agreement_id}/page", { params: { path: { agreement_id: id } } });
    data = answer.data;
    status = answer.response.status;
  } catch {
    // No answer: shown as an error below.
  }
  if (mine !== asked) return;
  contract.value = data ?? null;
  state.value = data ? "ready" : status === 404 ? "missing" : "error";
}
watch(() => route.params.id, (id) => id && void load(), { immediate: true });

const clientLinks = computed(() => session.person?.permissions.has("contracts.client.read") ?? false);
const subtitle = computed(() => {
  const c = contract.value;
  if (!c) return "";
  const dates = periodText(c.start_date, c.end_date);
  const payer = c.billed_to_name ? t("contractPage.billedTo", { name: c.billed_to_name }) : "";
  return [dates, payer].filter(Boolean).join(" · ")
    || t(c.total === null ? "contractPage.noTerms" : "contractPage.noDates");
});

const facts = computed(() => {
  const c = contract.value;
  if (!c) return [];
  const closed = c.status === "lost" || c.status === "cancelled";
  const person = (id: string | null, name: string | null) =>
    name ?? t(id ? "contractPage.unknownName" : "contractPage.notSet");
  return [
    { label: t("contractPage.total"),
      value: c.total === null ? t("contractList.notPriced") : moneyText(c.total, c.currency) },
    { label: t("contractPage.payer"), value: c.billed_to_name ?? t("contractPage.notChosen"),
      client: c.billed_to_id },
    { label: t("contractPage.owner"), value: person(c.owner_id, c.owner_name) },
    ...(c.status === "proposed"
      ? [{ label: t("contractPage.followUp"),
           value: c.follow_up_on ? dateText(c.follow_up_on, "long") : t("contractPage.notSet") }]
      : []),
    ...(["proposed", "agreed", "active"].includes(c.status)
      ? [{ label: t("contractPage.sla"), value: c.sla_policy_name ?? t("contractPage.notSet") }]
      : []),
    ...(closed && c.closed_reason && c.closed_on
      ? [{ label: t("contractPage.why"), wide: true,
           value: t("contractPage.whyBy", { reason: c.closed_reason, date: dateText(c.closed_on, "long"),
                                            name: c.closed_by_name ?? t("contractPage.unknownName") }) }]
      : []),
  ];
});
</script>

<template>
  <div class="text-text">
    <LoadingState v-if="state === 'loading'" />
    <ErrorState
      v-else-if="state === 'error'"
      @retry="load"
    />
    <EmptyState
      v-else-if="state === 'missing' || !contract"
      :title="t('contractPage.missing')"
      :text="t('contractPage.missingText')"
    />
    <div
      v-else
      data-testid="contract-page"
    >
      <nav
        :aria-label="t('contractPage.trail')"
        class="mb-3 text-sm text-ink-muted"
      >
        <RouterLink
          :to="{ name: 'contracts-list' }"
          class="link"
        >
          {{ t("contracts.title") }}
        </RouterLink>
        <span aria-hidden="true"> › </span>{{ contract.number }}
      </nav>
      <h2 class="flex flex-wrap items-center gap-x-2 text-xl wrap-anywhere">
        <span class="max-md:hidden">{{ contract.number }}</span>
        <span
          class="max-md:hidden"
          aria-hidden="true"
        >·</span>
        <RouterLink
          v-if="clientLinks"
          :to="{ name: 'contracts-client', params: { id: contract.client_id } }"
        >
          <bdi>{{ contract.client_name }}</bdi>
        </RouterLink>
        <bdi v-else>{{ contract.client_name }}</bdi>
        <span :class="['pill', STATUS_CHIP[contract.status as Status]]">
          {{ t(`contractList.status.${contract.status as Status}`) }}
        </span>
      </h2>
      <p class="text-ink-muted wrap-anywhere">
        <span class="md:hidden">{{ contract.number }} · </span>{{ subtitle }}
      </p>

      <CoverState
        class="mt-4"
        :cover="contract.cover"
        banner
      />

      <dl class="mt-4 flex flex-wrap gap-x-10 gap-y-3 card p-4 max-md:flex-col">
        <div
          v-for="fact in facts"
          :key="fact.label"
          :class="['min-w-0', fact.wide && 'basis-72 grow']"
        >
          <dt class="text-sm text-ink-muted">
            {{ fact.label }}
          </dt>
          <dd class="font-semibold text-ink-strong wrap-anywhere">
            <RouterLink
              v-if="fact.client && clientLinks"
              :to="{ name: 'contracts-client', params: { id: fact.client } }"
              class="link"
            >
              <bdi>{{ fact.value }}</bdi>
            </RouterLink>
            <bdi v-else>{{ fact.value }}</bdi>
          </dd>
        </div>
      </dl>

      <ContractLines
        :key="contract.id"
        class="mt-4"
        :contract="contract"
      />
      <ContractHistory
        class="mt-4"
        :history="contract.history"
      />
    </div>
  </div>
</template>
