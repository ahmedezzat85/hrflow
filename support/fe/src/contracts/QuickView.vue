<script setup lang="ts">
// A contract's quick view (CON-1c): a panel at the side of the list, on screens wider than a phone. It shows the
// same facts as the contract's page, with the first sites only, and a proposed deal can be marked as agreed here.
import { computed, ref, useId } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import ClientInitials from "@/clients/ClientInitials.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { contractFacts, moneyText, periodText, STATUS_CHIP, type ContractLine, type ContractPage, type ListRow, type Status } from "./contract";
import { openText } from "./billing/money";
import MoneyPills from "./billing/MoneyPills.vue";
import ContractHistory from "./ContractHistory.vue";
import CoverState from "./CoverState.vue";
import DealStep from "./DealStep.vue";
import { liveLines } from "./dealSteps";
import SignedFile from "./SignedFile.vue";

const FIRST_SITES = 4;
/** The page writes the dates under its heading; here they are the first of the terms. */
const facts = (c: ContractPage) => [
  { label: t("quickView.period"), value: periodText(c.start_date, c.end_date) || t("contractList.noDate") },
  ...contractFacts(c),
];

const emit = defineEmits<{ changed: [] }>();
const id = useId();
const session = useSession();
const dialog = ref<HTMLDialogElement | null>(null);
const row = ref<ListRow | null>(null);
const contract = ref<ContractPage | null>(null);
const failed = ref(false);
const stepForm = ref<InstanceType<typeof DealStep> | null>(null);
let asked = 0;

const may = (permission: string) => session.person?.permissions.has(permission) ?? false;

async function read(): Promise<ContractPage | null> {
  const mine = ++asked;
  const agreement_id = row.value!.id;
  const { data } = await api.GET("/api/agreements/{agreement_id}/page", { params: { path: { agreement_id } } })
    .catch(() => ({ data: undefined }));
  if (mine !== asked || !data) {
    if (mine === asked && !contract.value) failed.value = true;
    return null;
  }
  contract.value = data;
  return data;
}

function load(): void {
  failed.value = false;
  void read();
}

function open(chosen: ListRow): void {
  row.value = chosen;
  contract.value = null;
  dialog.value?.showModal();
  load();
}

function closed(): void {
  asked++;
  row.value = contract.value = null;
}

/** A cancelled line is no part of the contract, unless nothing else is left to show. */
const lines = computed(() => {
  if (!contract.value) return [];
  const live = liveLines(contract.value);
  return live.length ? live : contract.value.lines;
});
// The banner and the period speak for the whole contract. Where a line says otherwise, each line says its own,
// and every site is shown.
const said = (cover: ContractPage["cover"]) => JSON.stringify([cover.state, cover.note, cover.on]);
const coverDiffers = computed(() => lines.value.some((line) => said(line.cover) !== said(contract.value!.cover)));
const datesDiffer = computed(() => lines.value.some((line) =>
  line.start_date !== contract.value!.start_date || line.end_date !== contract.value!.end_date));

const sites = computed(() => {
  const found = new Map<string, { name: string; lines: ContractLine[] }>();
  for (const line of lines.value) {
    const site = found.get(line.site_id) ?? { name: line.site_name, lines: [] };
    site.lines.push(line);
    found.set(line.site_id, site);
  }
  return [...found].map(([key, site]) => ({ key, ...site }));
});
const shown = computed(() => (coverDiffers.value || datesDiffer.value ? sites.value : sites.value.slice(0, FIRST_SITES)));
const rest = computed(() => sites.value.slice(shown.value.length));
const restLines = computed(() => rest.value.reduce((sum, site) => sum + site.lines.length, 0));
/** Agreeing fixes the terms, so it is offered only where all of them can be seen here. */
const allSeen = computed(() => !datesDiffer.value && !rest.value.length);

defineExpose({ open });
</script>

<template>
  <dialog
    ref="dialog"
    :aria-labelledby="`${id}-title`"
    class="m-0 ml-auto h-dvh max-h-none w-[36rem] max-w-full border-0 border-l border-fv-line bg-surface p-0 text-left
      text-text shadow-dialog backdrop:bg-fv-scrim"
    @close="closed"
    @click.self="dialog?.close()"
  >
    <div
      v-if="row"
      class="flex h-full flex-col"
      data-testid="quick-view"
    >
      <div class="dialog-head">
        <ClientInitials
          :id="row.client_id"
          :name="row.client_name"
        />
        <div class="min-w-0 grow">
          <h2
            :id="`${id}-title`"
            class="dialog-title wrap-anywhere"
          >
            <bdi>{{ contract?.client_name ?? row.client_name }}</bdi>
          </h2>
          <p class="flex flex-wrap items-center gap-2 text-sm text-ink-muted">
            {{ row.number }}
            <span :class="['pill', STATUS_CHIP[(contract?.status ?? row.status) as Status]]">
              {{ t(`contractList.status.${(contract?.status ?? row.status) as Status}`) }}
            </span>
          </p>
        </div>
        <button
          type="button"
          class="btn-icon"
          :aria-label="t('clientSearch.close')"
          @click="dialog?.close()"
        >
          <AppIcon name="close" />
        </button>
      </div>

      <div class="dialog-body min-h-0 grow overflow-y-auto">
        <ErrorState
          v-if="failed"
          @retry="load"
        />
        <LoadingState v-else-if="!contract" />
        <div
          v-else
          class="grid gap-4"
        >
          <p
            v-if="coverDiffers"
            class="rounded-xl bg-fv-area-ochre-bg p-4 font-semibold text-fv-area-ochre-ink"
          >
            {{ t("quickView.mixed") }}
          </p>
          <CoverState
            v-else
            :cover="contract.cover"
            banner
          />
          <dl class="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1.5">
            <template
              v-for="fact in facts(contract)"
              :key="fact.label"
            >
              <dt class="text-sm text-ink-muted">
                {{ fact.label }}
              </dt>
              <dd class="min-w-0 font-semibold text-ink-strong wrap-anywhere">
                <bdi>{{ fact.value }}</bdi>
              </dd>
            </template>
          </dl>

          <section
            v-if="contract.money"
            class="grid gap-2 card p-3"
          >
            <MoneyPills :money="contract.money" />
            <template
              v-for="bill in contract.bills"
              :key="bill.request_id"
            >
              <p
                v-if="bill.total !== null"
                class="text-sm wrap-anywhere"
              >
                <bdi>{{ bill.number }}</bdi> · {{ t("billing.amounts", {
                  total: moneyText(bill.total, bill.currency), paid: moneyText(bill.paid ?? "0", bill.currency),
                  open: openText(bill.open, bill.currency) }) }}
              </p>
            </template>
          </section>

          <section>
            <h3 class="mb-2 font-semibold text-ink-strong">
              {{ t("contractPage.covered") }}
            </h3>
            <p
              v-if="!sites.length"
              class="text-sm text-ink-muted"
            >
              {{ t("contractList.noProducts") }}
            </p>
            <ul class="grid gap-2">
              <li
                v-for="site in shown"
                :key="site.key"
                class="card p-3 wrap-anywhere"
              >
                <p class="font-semibold text-ink-strong">
                  <bdi>{{ site.name }}</bdi>
                </p>
                <div
                  v-for="line in site.lines"
                  :key="line.id"
                  class="text-sm"
                >
                  <p class="text-ink-muted">
                    <bdi>{{ line.product_name }}</bdi>
                  </p>
                  <p v-if="datesDiffer">
                    {{ periodText(line.start_date, line.end_date) || t("contractList.noDate") }}
                  </p>
                  <CoverState
                    v-if="coverDiffers"
                    :cover="line.cover"
                  />
                </div>
              </li>
            </ul>
            <p
              v-if="rest.length"
              class="mt-2 text-sm text-ink-muted"
            >
              {{ t("quickView.more", { sites: String(rest.length), lines: String(restLines) }) }}
            </p>
          </section>

          <SignedFile
            :key="contract.id"
            :agreement-id="contract.id"
            :where="`${contract.number} · ${contract.client_name}`"
            :may-write="false"
          />
          <ContractHistory :history="contract.history" />
        </div>
      </div>

      <div class="dialog-foot justify-start! flex-wrap">
        <p
          v-if="contract?.status === 'proposed' && may('contracts.agreement.write') && !allSeen"
          class="w-full text-sm text-ink-muted"
        >
          {{ t("quickView.agreeThere") }}
        </p>
        <button
          v-if="contract?.status === 'proposed' && may('contracts.agreement.write') && allSeen"
          type="button"
          class="btn btn-fill"
          @click="stepForm?.open('agree')"
        >
          {{ t("dealStep.agree.button") }}
        </button>
        <RouterLink
          :to="{ name: 'contracts-contract', params: { id: row.id } }"
          class="btn btn-outline"
        >
          {{ t("quickView.full") }}
        </RouterLink>
      </div>
    </div>
  </dialog>
  <DealStep
    v-if="contract && may('contracts.agreement.write')"
    :key="contract.id"
    ref="stepForm"
    :contract="contract"
    :refresh="read"
    @done="emit('changed')"
    @unread="load"
  />
</template>
