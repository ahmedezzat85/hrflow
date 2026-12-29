<script setup lang="ts">
// "Renew" and "Make a contract" (CON-6): the steps of a new contract, filled by the server from the old ones. The client
// is already chosen; each line starts the day after what it renews and all end on one date.
import { computed, nextTick, ref, useId } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { dateText, moneyText } from "../contract";
import { amountText, cents, newDraft, priced, splitTotal, type Draft } from "../newContract";
import NewContractPrices from "../NewContractPrices.vue";
import { open as openLines, siteText, unique, type RenewalLine, type RenewalRow } from "./renewals";

type Prepared = components["schemas"]["Prepared"];
type Body = components["schemas"]["NewRenewal"];

const emit = defineEmits<{
  saved: [deal: components["schemas"]["Deal"], client: string, lines: number];
  /** What the list shows no longer stands: it is read again. */
  stale: [];
}>();

const STEPS = ["client", "products", "prices", "dates", "check"] as const;
const id = useId();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const step = ref(2);
const free = ref(false); // the contract after a free first year
const client = ref({ id: "", name: "" });
const lines = ref<RenewalLine[]>([]);
const ticked = ref<string[]>([]);
const prepared = ref<Prepared | null>(null); // of the ticked lines, as last asked
const payers = ref<{ value: string; label: string }[]>([]);
const draft = ref<Draft>(newDraft());
const owners = ref<{ value: string; label: string }[]>([]);
const owner = ref("");
const followUp = ref("");
const reading = ref(false);
const saving = ref(false); // only a save keeps the window from being closed
const busy = computed(() => reading.value || saving.value);
const missing = ref(""); // why the step did not go on
const gone = ref(""); // someone else was first: nothing more can be saved from this form
let visit = 0; // a late answer of a closed or reopened form is dropped
// A save that got no answer may be stored: with nothing changed it is sent again exactly as it was.
let unanswered: { chosen: string; body: Body } | null = null;

const title = computed(() => t(free.value ? "renewals.renew.freeTitle" : "renewals.renew.title"));
const subtitle = computed(() => `${t("newContract.step", { step: String(step.value) })} · ${client.value.name}`);
const chosen = computed(() => lines.value.filter((line) => ticked.value.includes(line.entitlement_id)));
const named = computed(() => (prepared.value?.lines ?? []).map((line) =>
  ({ key: line.entitlement_id, site: line.site_name, product: line.product_name })));
const starts = computed(() => unique((prepared.value?.lines ?? []).map((line) => line.starts_on)).sort());
const contracts = computed(() => unique(chosen.value.flatMap((line) => (line.agreement_number ?? []))));
const price = computed(() => priced(draft.value));
const lastTime = computed(() => (prepared.value?.last_total
  ? t("renewals.renew.lastTime", { amount: moneyText(prepared.value.last_total, prepared.value.currency) }) : undefined));
/** Lines whose old price was not for about a year: what it was for, and what is offered for a full year. */
const suggested = computed(() => (prepared.value?.lines ?? []).flatMap((line) => {
  if (line.priced_days === null || line.amount === null || line.currency === null) return [];
  const values = { amount: moneyText(line.amount, line.currency), days: String(line.priced_days) };
  return [{ key: line.entitlement_id, name: `${line.site_name} · ${line.product_name}`,
    text: line.price === null ? t("renewals.renew.noSuggestion", values)
      : t("renewals.renew.suggested", { ...values, price: moneyText(line.price, line.currency) }) }];
}));
const day = (value: string): string => dateText(value, "long");

function said(line: RenewalLine): string {
  const next = new Date(`${line.ends_on}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return [line.agreement_number,
    t(line.days_left < 0 ? "renewals.renew.ended" : "renewals.renew.ends", { date: day(line.ends_on) }),
    t("renewals.renew.newFrom", { date: day(next.toISOString().slice(0, 10)) })].filter(Boolean).join(" · ");
}

async function open(row: RenewalRow, freeYear: boolean): Promise<void> {
  const mine = ++visit;
  step.value = 2;
  free.value = freeYear;
  client.value = { id: row.client_id, name: row.client_name };
  lines.value = openLines(row);
  ticked.value = lines.value.map((line) => line.entitlement_id);
  prepared.value = null;
  payers.value = [];
  draft.value = newDraft();
  owners.value = [];
  owner.value = followUp.value = missing.value = gone.value = "";
  reading.value = saving.value = false;
  unanswered = null;
  await dialog.value?.open();
  if (mine === visit) await prepare();
}

/** Who paid so far, the client, and the distributors these lines came through, by name. */
async function readPayers(found: Prepared): Promise<{ value: string; label: string }[] | null> {
  const { data } = await api.GET("/api/clients/{client_id}", { params: { path: { client_id: found.client_id } } });
  if (!data) return null;
  const by = new Map([[data.id, data.name]]);
  for (const line of found.lines) {
    const seller = data.products.find((one) => one.id === line.client_product_id)?.distributor;
    if (seller && !seller.archived) by.set(seller.id, seller.name);
  }
  if (!by.has(found.billed_to_id)) {
    const other = (await api.GET("/api/clients/{client_id}",
      { params: { path: { client_id: found.billed_to_id } } })).data;
    if (!other) return null; // nobody is billed who is not shown by name
    by.set(other.id, other.name);
  }
  return [...by].map(([value, label]) => ({ value, label }));
}

/** The form as the server fills it for the ticked lines. */
async function prepare(): Promise<boolean> {
  const mine = visit;
  const wanted = [...ticked.value];
  missing.value = "";
  reading.value = true;
  let found: Prepared | undefined;
  let names: { value: string; label: string }[] | null = null;
  let why = t("renewals.renew.unread");
  try {
    const { data, error, response } = await api.GET("/api/renewals/prepare",
      { params: { query: { entitlement_id: wanted } } });
    if (mine !== visit) return false;
    // Moved to another client since the list was read: the form would name one client and save for another.
    if (data && data.client_id !== client.value.id) gone.value = t("renewals.renew.moved");
    else if (data) {
      found = data;
      names = await readPayers(data);
    } else if (response.status === 409) taken(error as components["schemas"]["RenewalTaken"]);
    else if (response.status === 404) gone.value = t("renewals.renew.moved");
    else if (response.status === 422) why = refused(String((error as { detail?: unknown }).detail));
    else if (response.status === 403) why = t("newContract.save.notAllowed");
  } catch {
    // Said below.
  }
  if (mine !== visit) return false;
  reading.value = false;
  if (gone.value) return false;
  if (!found || !names) {
    missing.value = why;
    return false;
  }
  prepared.value = found;
  payers.value = names;
  fill(found);
  return true;
}

/** Filled from the old contracts, with prices for a year; what they do not say stays as the form has it. */
function fill(found: Prepared): void {
  const keys = found.lines.map((line) => line.entitlement_id);
  const old = found.lines.map((line) => (line.price === null ? null : cents(line.price)));
  const total = found.total === null ? null : cents(found.total);
  // Lines that did not cost the same keep their own shares.
  const own = total !== null && splitTotal(total, keys.length).some((share, n) => share !== old[n]);
  // Only some lines have no suggestion: a price for each line, so that the others are filled in and those are typed.
  const some = total === null && found.last_total !== null && old.some((one) => one !== null);
  draft.value = { ...draft.value, ticked: keys, currency: found.currency, pricing: some ? "per_line" : "total",
    total: total === null ? "" : amountText(total),
    amounts: own || some ? Object.fromEntries(keys.map((key, n) => [key, found.lines[n]!.price ?? ""])) : {},
    billedTo: found.billed_to_id, endsOn: found.end_date };
}

function refused(detail: string): string {
  const texts: Record<string, () => string> = {
    "not on the list": () => t("renewals.renew.refused.notListed"),
    "product removed": () => t("renewals.renew.refused.removed"),
    "cannot be renewed": () => t("renewals.renew.refused.notRenewable"),
    "already covered": () => t("newContract.save.covered"),
    "payer cannot be chosen": () => t("newContract.save.payer"),
    "owner cannot be chosen": () => t("newContract.save.owner"),
    "owner and follow-up are needed": () => t("newContract.save.ownerNeeded"),
  };
  return texts[detail]?.() ?? t("newContract.save.refused");
}

function taken(other: components["schemas"]["RenewalTaken"]): void {
  const values = { number: other.number, date: day(other.at.slice(0, 10)) };
  gone.value = other.by ? t("renewals.renew.taken", { ...values, name: other.by })
    : t("renewals.renew.takenUnnamed", values);
}

const same = (): boolean => !!prepared.value && prepared.value.lines.length === ticked.value.length
  && prepared.value.lines.every((line) => ticked.value.includes(line.entitlement_id));

async function readOwners(): Promise<void> {
  const mine = visit;
  const { data } = await api.GET("/api/agreements/owners").catch(() => ({ data: undefined }));
  if (mine !== visit) return;
  if (!data) {
    missing.value = t("newContract.save.ownersFailed");
    return;
  }
  owners.value = data.people.map((person) => ({ value: person.id, label: person.name }));
  const known = (one?: string | null) => data.people.find((person) => person.id === one)?.id;
  owner.value ||= known(prepared.value?.owner_id) ?? known(data.me) ?? "";
}

async function next(): Promise<void> {
  missing.value = "";
  if (step.value === 2) {
    if (!ticked.value.length) {
      missing.value = t("renewals.renew.none");
      return;
    }
    if (!same() && !await prepare()) return;
  } else if (step.value === 3) {
    if (price.value.problem) {
      missing.value = t(`newContract.price.${price.value.problem}`);
      return;
    }
  } else {
    const latest = starts.value.at(-1)!;
    if (!draft.value.endsOn || draft.value.endsOn < latest) {
      missing.value = t("renewals.renew.endEarly", { date: day(latest) });
      return;
    }
    void readOwners();
  }
  step.value += 1;
}

function back(): void {
  missing.value = "";
  step.value -= 1;
}

const checks = computed(() => [
  { label: t("renewals.renew.checkLines"), value: named.value.length === 1 ? t("renewals.renew.oneLine")
    : t("renewals.renew.lines", { n: String(named.value.length) }) },
  { label: t("renewals.renew.checkPrice"), value: price.value.shown === null ? t("newContract.check.notPriced")
    : t("renewals.renew.beforeTax", { amount: moneyText(amountText(price.value.shown), draft.value.currency) }) },
  { label: t("renewals.renew.checkDates"), value: starts.value.length
    ? t(starts.value.length === 1 ? "renewals.renew.period" : "renewals.renew.periodAll",
      { start: starts.value.map(day).join(", "), end: day(draft.value.endsOn || starts.value[0]!) })
    : "" },
  { label: t("renewals.renew.checkFree"), value: t("renewals.renew.free") },
]);

async function save(agreed: boolean): Promise<void> {
  const found = prepared.value;
  if (busy.value || session.savesBlocked || !found) return;
  missing.value = "";
  if (!agreed && !(owner.value && followUp.value)) {
    missing.value = t("newContract.save.ownerNeeded");
    return;
  }
  const mine = visit;
  const { total, amounts } = priced(draft.value);
  const terms = { agreed, currency: draft.value.currency, pricing: draft.value.pricing, total,
    billed_to_id: draft.value.billedTo, end_date: draft.value.endsOn,
    owner_id: agreed ? null : owner.value, follow_up_on: agreed ? null : followUp.value };
  const sent = JSON.stringify([terms, amounts, found.lines]);
  const body: Body = unanswered?.chosen === sent ? unanswered.body : { ...terms, id: draft.value.id,
    client_id: found.client_id, lines: found.lines.map((line, n) => ({ entitlement_id: line.entitlement_id,
      version: line.version, agreement_version: line.agreement_version, client_product_id: line.client_product_id,
      amount: amounts[n] })) };
  unanswered = { chosen: sent, body };
  saving.value = true;
  let why = t("newContract.save.failed");
  try {
    const { data, error, response } = await api.POST("/api/renewals", { body });
    if (mine !== visit) return;
    if (response.status < 500) unanswered = null;
    if (data) {
      saving.value = false; // unlocked, so that it closes
      await nextTick();
      dialog.value?.close();
      emit("saved", data, client.value.name, body.lines.length);
      return;
    }
    const detail = String((error as { detail?: unknown } | undefined)?.detail);
    if (response.status === 409 && detail === "already renewed") {
      taken(error as components["schemas"]["RenewalTaken"]);
    } else if (response.status === 404 || (response.status === 409 && detail === "changed meanwhile")) {
      gone.value = t("renewals.renew.moved");
    } else if (response.status === 409) why = t("newContract.save.changed");
    else if (response.status === 422) why = refused(detail);
    else if (response.status === 403) why = t("newContract.save.notAllowed");
  } catch {
    // No answer: the same id is sent again, so pressing again cannot save it twice.
  }
  if (mine !== visit) return;
  saving.value = false;
  if (!gone.value) missing.value = why;
}

function latest(): void {
  dialog.value?.close();
  emit("stale");
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    :title="title"
    :text="subtitle"
    :locked="saving"
    @closed="visit += 1"
  >
    <div data-testid="renew-form">
      <div
        v-if="gone"
        role="alert"
        class="rounded-lg bg-fv-area-ochre-bg p-3 text-fv-area-ochre-ink wrap-anywhere"
      >
        <p class="font-semibold">
          {{ t("renewals.renew.nothing") }}
        </p>
        <p class="text-sm">
          {{ gone }}
        </p>
      </div>
      <template v-else>
        <ol
          class="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm"
          :aria-label="t('newContract.steps')"
        >
          <li
            v-for="(name, n) in STEPS"
            :key="name"
            :aria-current="n + 1 === step ? 'step' : undefined"
            :class="n + 1 === step ? 'font-semibold text-accent-text' : 'text-ink-muted max-sm:sr-only'"
          >
            {{ n + 1 }}. {{ t(`newContract.stepName.${name}`) }}
          </li>
        </ol>

        <div
          v-if="step === 2"
          class="grid gap-3"
        >
          <div
            v-if="!free"
            class="rounded-lg bg-brand-wash p-3 text-sm"
          >
            <p class="font-semibold text-ink-strong">
              {{ t("renewals.renew.isNew") }}
            </p>
            <p>
              {{ contracts.length === 1 ? t("renewals.renew.unchangedOne", { number: contracts[0]! })
                : t("renewals.renew.unchanged") }}
            </p>
          </div>
          <fieldset class="grid gap-2">
            <legend class="mb-2 font-semibold text-ink-strong">
              {{ t(free ? "renewals.renew.whichFree" : "renewals.renew.which") }}
            </legend>
            <label
              v-for="line in lines"
              :key="line.entitlement_id"
              class="card flex items-start gap-3 p-3"
            >
              <input
                v-model="ticked"
                type="checkbox"
                :value="line.entitlement_id"
                :disabled="busy"
                class="mt-1"
              >
              <span class="min-w-0 wrap-anywhere">
                <bdi class="block font-semibold">{{ siteText(line) }} · {{ line.product_name }}</bdi>
                <span class="text-sm text-ink-muted">{{ said(line) }}</span>
              </span>
            </label>
          </fieldset>
          <LoadingState v-if="busy" />
        </div>

        <div
          v-else-if="step === 3"
          class="grid gap-4"
        >
          <div
            v-if="suggested.length"
            class="rounded-lg bg-brand-wash p-3 text-sm wrap-anywhere"
            data-testid="renew-suggested"
          >
            <p class="font-semibold text-ink-strong">
              {{ t("renewals.renew.notAYear") }}
            </p>
            <ul class="mt-1 grid gap-1">
              <li
                v-for="line in suggested"
                :key="line.key"
              >
                <bdi class="block font-semibold">{{ line.name }}</bdi>
                {{ line.text }}
              </li>
            </ul>
          </div>
          <NewContractPrices
            v-model:draft="draft"
            :named="named"
            :payers="payers"
            :billed-to="draft.billedTo"
            :hint="lastTime"
          />
        </div>

        <div
          v-else-if="step === 4"
          class="grid gap-4"
        >
          <ul
            v-if="named.length > 1"
            class="card divide-y divide-fv-line"
            data-testid="renew-starts"
          >
            <li
              v-for="line in prepared!.lines"
              :key="line.entitlement_id"
              class="flex flex-wrap justify-between gap-x-4 px-3 py-2 text-sm"
            >
              <bdi class="min-w-0 wrap-anywhere">{{ line.site_name }} · {{ line.product_name }}</bdi>
              <span>{{ day(line.starts_on) }}</span>
            </li>
          </ul>
          <div class="grid gap-4 sm:grid-cols-2">
            <dl
              v-if="named.length === 1"
              class="min-w-0"
            >
              <dt class="field-label">
                {{ t("renewals.renew.startDate") }}
              </dt>
              <dd class="font-semibold text-ink-strong">
                {{ day(starts[0]!) }}
              </dd>
              <dd class="mt-1 text-sm text-ink-muted">
                {{ t("renewals.renew.startHint") }}
              </dd>
            </dl>
            <div class="min-w-0">
              <label
                :for="`${id}-end`"
                class="field-label"
              >{{ t(named.length === 1 ? "renewals.renew.endDate" : "renewals.renew.endAll") }}</label>
              <input
                :id="`${id}-end`"
                v-model="draft.endsOn"
                type="date"
                :min="starts.at(-1)"
                class="field"
              >
              <p class="mt-1 text-sm text-ink-muted">
                {{ t("renewals.renew.endHint") }}
              </p>
            </div>
          </div>
        </div>

        <div
          v-else
          class="grid gap-4"
        >
          <dl
            class="grid gap-2"
            data-testid="renew-checks"
          >
            <div
              v-for="check in checks"
              :key="check.label"
            >
              <dt class="font-semibold text-ink-strong">
                {{ check.label }}
              </dt>
              <dd class="text-sm text-ink-muted wrap-anywhere">
                {{ check.value }}
              </dd>
            </div>
          </dl>
          <div class="grid gap-4 sm:grid-cols-2">
            <div class="min-w-0">
              <label
                :for="`${id}-owner`"
                class="field-label"
              >{{ t("contractPage.owner") }}</label>
              <SelectField
                :id="`${id}-owner`"
                v-model="owner"
                :options="owners"
                :placeholder="t('contractPage.notChosen')"
              />
            </div>
            <div class="min-w-0">
              <label
                :for="`${id}-follow`"
                class="field-label"
              >{{ t("contractPage.followUp") }}</label>
              <input
                :id="`${id}-follow`"
                v-model="followUp"
                type="date"
                class="field"
              >
            </div>
          </div>
          <div class="rounded-lg bg-brand-wash p-3 text-sm">
            <p class="font-semibold text-ink-strong">
              {{ t("newContract.check.next") }}
            </p>
            <p>{{ t("newContract.check.deal") }}</p>
            <p>{{ t("newContract.check.agreed") }}</p>
            <p v-if="!draft.billedTo || !price.shown">
              {{ t("newContract.check.cannotAgree") }}
            </p>
          </div>
        </div>

        <p
          v-if="missing"
          role="alert"
          class="mt-3 text-sm text-fv-area-danger-ink"
        >
          {{ missing }}
        </p>
      </template>
    </div>

    <template #buttons>
      <template v-if="gone">
        <button
          type="button"
          class="btn btn-link"
          @click="dialog?.close()"
        >
          {{ t("renewals.renew.close") }}
        </button>
        <button
          type="button"
          class="btn btn-fill"
          @click="latest"
        >
          {{ t("renewals.renew.latest") }}
        </button>
      </template>
      <template v-else>
        <button
          v-if="step > 2"
          type="button"
          class="btn btn-outline mr-auto"
          :disabled="busy"
          @click="back"
        >
          {{ t("newContract.back") }}
        </button>
        <button
          type="button"
          class="btn btn-link"
          :disabled="saving"
          @click="dialog?.close()"
        >
          {{ t("newContract.cancel") }}
        </button>
        <button
          v-if="step < 5"
          type="button"
          class="btn btn-fill"
          :disabled="busy"
          @click="next"
        >
          {{ t(`newContract.nextButton.${step as 2 | 3 | 4}`) }}
        </button>
        <template v-else>
          <SaveButton
            :disabled="busy || !draft.billedTo || !price.shown"
            @click="save(true)"
          >
            {{ t("newContract.save.asAgreed") }}
          </SaveButton>
          <SaveButton
            primary
            :disabled="busy"
            @click="save(false)"
          >
            {{ t("newContract.save.asDeal") }}
          </SaveButton>
        </template>
      </template>
    </template>
  </AppDialog>
</template>
