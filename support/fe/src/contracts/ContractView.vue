<script setup lang="ts">
// One contract's page (CON-1c): its cover today, its terms, its lines by site and its history. A proposed deal is moved on from here,
// and an agreed one moved back.
import { computed, nextTick, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import AddLines from "./AddLines.vue";
import AskInvoice from "./billing/AskInvoice.vue";
import ContractBills from "./billing/ContractBills.vue";
import { useDue } from "./billing/due";
import SendAgain from "./billing/SendAgain.vue";
import { contractFacts, dateText, periodText, STATUS_CHIP, type ContractPage, type Status } from "./contract";
import ContractHistory from "./ContractHistory.vue";
import ContractLines from "./ContractLines.vue";
import CoverState from "./CoverState.vue";
import DealStep, { type Step } from "./DealStep.vue";
import EndActions from "./EndActions.vue";
import FollowUpForm from "./FollowUpForm.vue";
import { sameDecision, useGrace, type Given } from "./grace";
import GraceDialog from "./GraceDialog.vue";
import NewContract from "./NewContract.vue";
import ReleaseActions from "./ReleaseActions.vue";
import SignedFile from "./SignedFile.vue";
import PolicyDialog from "./sla/PolicyDialog.vue";

const route = useRoute();
const session = useSession();
const contract = ref<ContractPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "error">("loading");
const notice = ref<"agree" | "back" | null>(null);
const stepForm = ref<InstanceType<typeof DealStep> | null>(null);
const followUpForm = ref<InstanceType<typeof FollowUpForm> | null>(null);
const dealForm = ref<InstanceType<typeof NewContract> | null>(null);
const dealSaved = ref(false);
const release = ref<InstanceType<typeof ReleaseActions> | null>(null);
const policyNow = ref(""); // the policy just chosen, said above the page
const policyForm = ref<InstanceType<typeof PolicyDialog> | null>(null);
const ending = ref<InstanceType<typeof EndActions> | null>(null);
const addForm = ref<InstanceType<typeof AddLines> | null>(null);
let asked = 0;

const mayWrite = computed(() => session.person?.permissions.has("contracts.agreement.write") ?? false);
const mayChoose = computed(() => session.person?.permissions.has("contracts.sla.manage") ?? false);
function done(step: Step): void {
  policyNow.value = "";
  notice.value = step === "lost" ? null : step;
}
// A proposed deal's products and price; the form reads the client, so it needs that right too.
// The window stays when someone else moved the deal on meanwhile, so that its answer is seen.
const mayFillDeals = computed(() => mayWrite.value && (session.person?.permissions.has("contracts.client.read") ?? false));
const mayEditTerms = computed(() => mayFillDeals.value && contract.value?.status === "proposed");
function editTerms(): void {
  dealSaved.value = false;
  notice.value = null;
  policyNow.value = "";
  if (contract.value) void dealForm.value?.openDeal(contract.value);
}
async function dealTried(saved: boolean): Promise<void> {
  const now = await refresh();
  if (!saved) return;
  dealSaved.value = true;
  if (!now) state.value = "error";
}
// The whole page is read again, with nothing to press until it is here: the new version must never sit on old terms,
// which someone else may have changed (a price, then agreed without being seen).
function chose(now: { name: string }): void {
  void load();
  policyNow.value = now.name;
}

async function load(): Promise<void> {
  const mine = ++asked;
  const id = route.params.id as string;
  notice.value = null;
  policyNow.value = "";
  dealSaved.value = false;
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
/** The page as it is now, without clearing the screen: a window over it stays open. */
async function refresh(): Promise<ContractPage | null> {
  const mine = ++asked;
  const id = route.params.id as string;
  const { data } = await api.GET("/api/agreements/{agreement_id}/page", { params: { path: { agreement_id: id } } })
    .catch(() => ({ data: undefined }));
  if (mine !== asked || !data) return null;
  contract.value = data;
  return data;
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

// Grace (CON-5a): the button is there while a cover of this contract may get it, or got it lately.
const grace = useGrace(() => (contract.value && ["active", "ended"].includes(contract.value.status)
  ? { client: contract.value.client_id, stamp: `${contract.value.id}:${contract.value.version}` } : null));
const graceCovers = computed(() => (grace.found.value?.covers ?? [])
  .filter((cover) => cover.agreement_id === contract.value?.id));
/** What the button opens on: the first that may still get it, else what was given. */
const graceDue = computed(() => {
  const all = graceCovers.value;
  const one = all.find((cover) => !cover.given) ?? all[0];
  return one ? sameDecision(one, all) : null;
});
const graceForm = ref<InstanceType<typeof GraceDialog> | null>(null);
/** What was just given, line by line: other lines of the contract may end on another day and have none. */
const graceDone = ref<string[] | null>(null);
watch(() => route.params.id, () => (graceDone.value = null));
function graceGiven(given: Given[]): void {
  graceDone.value = given.map(({ cover, until }) => t("grace.doneClient",
    { what: `${cover.site_name} · ${cover.product_name}`, date: dateText(until, "long") }));
}
/** Once grace is, or may be, saved the cover shown is out of date: it is read again, or none is shown. */
async function graceTried(saved: boolean): Promise<void> {
  void grace.read();
  if (saved) return void load();
  const mine = asked + 1;
  if (!(await refresh()) && mine === asked) state.value = "error";
}
// "Ask for invoice" (BIL-1b): there while an agreed or active contract has a line that was not asked for. A refused
// request (BIL-2b) is said above the page to everyone who sees it.
const askForm = ref<InstanceType<typeof AskInvoice> | null>(null);
const mayAsk = computed(() => session.person?.permissions.has("contracts.billing.request") ?? false);
const billing = useDue(() => (contract.value && ["agreed", "active", "ended"].includes(contract.value.status)
  ? { id: contract.value.id, stamp: `${contract.value.id}:${contract.value.version}` } : null));
const invoiceAsked = ref<"asked" | "again" | null>(null);
watch(() => route.params.id, () => (invoiceAsked.value = null));
const askedBanner = ref<HTMLElement | null>(null);
// The button that was pressed goes away: the focus moves to what was done.
async function invoiceDone(how: "asked" | "again" = "asked"): Promise<void> {
  invoiceAsked.value = how;
  await nextTick();
  askedBanner.value?.focus();
}
const endedLines = computed(() => (mayAsk.value
  ? billing.due.value?.lines.filter((line) => line.ended_on) ?? [] : []));
const refusals = computed(() => billing.due.value?.refused ?? []);
const refusal = ref<InstanceType<typeof SendAgain> | null>(null);
function seeWhy(requestId: string): void {
  invoiceAsked.value = null;
  if (contract.value) void refusal.value?.open({ id: contract.value.id, number: contract.value.number,
    client: contract.value.client_name, requestId });
}
function askInvoice(): void {
  invoiceAsked.value = null;
  if (contract.value) void askForm.value?.open({ id: contract.value.id, number: contract.value.number,
    client: contract.value.client_name });
}
async function askTried(): Promise<void> {
  const mine = asked + 1;
  if (!(await refresh()) && mine === asked) state.value = "error";
  void billing.read();
}

const inGrace = computed(() => contract.value?.lines.some((line) => line.grace_until) ?? false);

const facts = computed(() => (contract.value ? contractFacts(contract.value) : []));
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
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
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
        </div>
        <div class="flex flex-wrap justify-end gap-2 empty:hidden">
          <button
            v-if="ending?.action"
            type="button"
            class="btn btn-outline"
            @click="ending.open()"
          >
            {{ ending.action.label }}
          </button>
          <button
            v-if="mayFillDeals && contract.status === 'active'"
            type="button"
            class="btn btn-outline"
            @click="addForm?.open()"
          >
            {{ t("addLines.button") }}
          </button>
          <div
            v-if="mayWrite && (contract.status === 'proposed' || contract.status === 'agreed')"
            class="flex flex-wrap gap-2"
            data-testid="deal-actions"
          >
            <template v-if="contract.status === 'proposed'">
              <button
                type="button"
                class="btn btn-outline"
                @click="stepForm?.open('lost')"
              >
                {{ t("dealStep.lost.button") }}
              </button>
              <button
                type="button"
                class="btn btn-outline"
                @click="followUpForm?.open()"
              >
                {{ t("dealStep.edit.title") }}
              </button>
              <button
                type="button"
                class="btn btn-fill"
                @click="stepForm?.open('agree')"
              >
                {{ t("dealStep.agree.button") }}
              </button>
            </template>
            <button
              v-else
              type="button"
              class="btn btn-outline"
              @click="stepForm?.open('back')"
            >
              {{ t("dealStep.back.button") }}
            </button>
          </div>
          <button
            v-if="release?.headerAction"
            type="button"
            class="btn btn-fill"
            @click="release.open()"
          >
            {{ release.headerAction.label }}
          </button>
          <button
            v-if="mayAsk && billing.due.value?.lines.length"
            type="button"
            class="btn btn-fill"
            @click="askInvoice"
          >
            {{ t("billing.ask.button") }}
          </button>
          <button
            v-if="graceDue"
            type="button"
            class="btn btn-outline"
            @click="graceForm?.open(graceDue)"
          >
            {{ t("grace.button") }}
          </button>
        </div>
      </div>

      <div
        v-if="graceDone"
        role="status"
        class="mt-4 rounded-lg bg-fv-area-green-bg p-4 text-fv-area-green-ink"
      >
        <p class="font-semibold">
          {{ t("grace.done") }}
        </p>
        <p class="text-sm">
          {{ t(graceDone.length ? "grace.doneContract" : "grace.doneUnsaid") }}
        </p>
        <ul class="text-sm wrap-anywhere">
          <li
            v-for="each in graceDone"
            :key="each"
          >
            <bdi>{{ each }}</bdi>
          </li>
        </ul>
      </div>
      <div
        v-if="grace.failed.value"
        class="mt-4 flex flex-wrap items-center gap-2 text-sm text-ink-muted"
      >
        <p>{{ t("grace.unread") }}</p>
        <button
          type="button"
          class="btn btn-link"
          @click="grace.read()"
        >
          {{ t("states.retry") }}
        </button>
      </div>
      <div
        v-for="each in refusals"
        :key="each.request_id"
        class="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink"
      >
        <p class="font-semibold">
          {{ t("billing.refusedOn", { day: dateText(each.on, "long") }) }}
        </p>
        <button
          type="button"
          class="btn btn-outline"
          @click="seeWhy(each.request_id)"
        >
          {{ t("billing.seeWhy") }}
        </button>
      </div>
      <ul
        v-if="endedLines.length"
        class="mt-4 rounded-lg bg-fv-area-ochre-bg p-4 text-sm text-fv-area-ochre-ink wrap-anywhere"
      >
        <li
          v-for="line in endedLines"
          :key="line.line_id"
        >
          {{ t("billing.endedLine", { product: line.product_name, site: line.site_name, day: dateText(line.ended_on!) }) }}
        </li>
      </ul>
      <div
        v-if="billing.failed.value"
        class="mt-4 flex flex-wrap items-center gap-2 text-sm text-ink-muted"
      >
        <p>{{ t("billing.unread") }}</p>
        <button
          type="button"
          class="btn btn-link"
          @click="billing.read()"
        >
          {{ t("billing.retry") }}
        </button>
      </div>
      <div
        v-if="invoiceAsked"
        ref="askedBanner"
        role="status"
        tabindex="-1"
        class="mt-4 rounded-lg bg-fv-area-green-bg p-4 font-semibold text-fv-area-green-ink"
      >
        {{ t(invoiceAsked === "again" ? "billing.sentAgain" : "billing.done") }}
      </div>
      <SendAgain
        ref="refusal"
        @tried="askTried"
        @sent-again="invoiceDone('again')"
      />
      <AskInvoice
        v-if="mayAsk"
        ref="askForm"
        @tried="askTried"
        @asked="invoiceDone()"
      />
      <GraceDialog
        ref="graceForm"
        :client-name="contract.client_name"
        :longest-days="grace.found.value?.longest_days ?? 0"
        @tried="graceTried"
        @given="graceGiven"
      />

      <div
        v-if="notice"
        role="status"
        class="mt-4 rounded-lg bg-fv-area-green-bg p-4 text-fv-area-green-ink"
      >
        <p class="font-semibold">
          {{ t(`dealStep.${notice}.done`) }}
        </p>
        <p class="text-sm">
          {{ t(`dealStep.${notice}.doneText`) }}
        </p>
      </div>

      <div
        v-if="dealSaved"
        role="status"
        class="mt-4 rounded-lg bg-fv-area-green-bg p-4 font-semibold text-fv-area-green-ink"
      >
        {{ t("editDeal.saved") }}
      </div>
      <EndActions
        :key="`end-${contract.id}`"
        ref="ending"
        class="mt-4"
        :contract="contract"
        :refresh="refresh"
        @unread="state = 'error'"
      />
      <ReleaseActions
        :key="`release-${contract.id}`"
        ref="release"
        class="mt-4"
        :contract="contract"
        :refresh="refresh"
        @unread="state = 'error'"
      />
      <div
        v-if="policyNow"
        role="status"
        class="mt-4 rounded-lg bg-fv-area-green-bg p-4 text-fv-area-green-ink wrap-anywhere"
      >
        <p class="font-semibold">
          {{ t("contractPolicy.saved") }}
        </p>
        <p class="text-sm">
          {{ t("contractPolicy.savedText", { name: policyNow }) }}
        </p>
      </div>

      <p
        v-if="inGrace"
        class="mt-4 text-sm font-semibold text-ink-strong"
        data-testid="term-label"
      >
        {{ t("grace.termLabel") }}
      </p>
      <CoverState
        :class="inGrace ? 'mt-1' : 'mt-4'"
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
            <template v-if="fact.sla && mayChoose">
              <span aria-hidden="true"> · </span>
              <button
                type="button"
                class="link"
                :aria-label="t('contractPolicy.changeLabel')"
                @click="policyForm?.open()"
              >
                {{ t("contractPolicy.change") }}
              </button>
            </template>
          </dd>
        </div>
      </dl>

      <ContractBills
        :key="`bills-${contract.id}`"
        class="mt-4"
        :contract="contract"
        @changed="refresh"
      />

      <AddLines
        v-if="mayFillDeals"
        :key="`add-${contract.id}`"
        ref="addForm"
        :contract="contract"
        :refresh="refresh"
        @unread="state = 'error'"
      />
      <ContractLines
        :key="contract.id"
        class="mt-4"
        :contract="contract"
        :editable="mayEditTerms"
        @edit="editTerms"
      />
      <div class="mt-4 grid items-start gap-4 lg:grid-cols-2">
        <SignedFile
          :key="`file-${contract.id}`"
          class="min-w-0"
          :agreement-id="contract.id"
          :where="`${contract.number} · ${contract.client_name}`"
          :may-write="mayWrite"
        />
        <ContractHistory
          class="min-w-0"
          :history="contract.history"
        />
      </div>
      <PolicyDialog
        v-if="mayChoose"
        :key="`policy-${contract.id}`"
        ref="policyForm"
        :agreement-id="contract.id"
        :where="`${contract.number} · ${contract.client_name}`"
        @saved="chose"
      />
      <template v-if="mayWrite">
        <DealStep
          :key="`step-${contract.id}`"
          ref="stepForm"
          :contract="contract"
          :refresh="refresh"
          :may-fill="mayEditTerms"
          @done="done"
          @fill="editTerms"
          @unread="state = 'error'"
        />
        <NewContract
          v-if="mayFillDeals"
          :key="`terms-${contract.id}`"
          ref="dealForm"
          @tried="dealTried"
        />
        <FollowUpForm
          :key="`follow-${contract.id}`"
          ref="followUpForm"
          :contract="contract"
          :refresh="refresh"
          @unread="state = 'error'"
        />
      </template>
    </div>
  </div>
</template>
