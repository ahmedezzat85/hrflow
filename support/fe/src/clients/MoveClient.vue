<script setup lang="ts">
// Moving everything of a duplicate client to the right one (CON-12), in three steps: the right client, the sites, then a
// check of what moves. Nothing is saved before the last button, and the server refuses it when anything that was
// previewed has changed.
import { computed, nextTick, ref, useId, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import type { Chosen, ClientPage } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";
import { justMoved, moveProblem, type MoveOverlap, type MovePreview } from "./moving";
import { dateText } from "./products";

const props = defineProps<{ client: ClientPage }>();

const id = useId();
const route = useRoute();
const router = useRouter();
const session = useSession();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const body = ref<HTMLElement | null>(null);

const step = ref<1 | 2 | 3>(1);
const right = ref<Chosen | null>(null);
const preview = ref<MovePreview | null>(null);
// By the duplicate's site. `join` is null when an earlier choice no longer works: the person chooses again.
const joins = ref<Record<string, { join: boolean | null; same: string }>>({});
const moved = ref<{ id: string; name: string } | null>(null); // moved already: nothing left to do here
const reason = ref("");
const busy = ref(false);
const problem = ref("");
const outdated = ref<string | null>(null); // why the preview is no longer true
const blank = ref(false); // "Move" was pressed with no reason

let asked = 0; // answers to an earlier question, or to a window since closed, are dropped

function reset(): void {
  asked += 1;
  step.value = 1;
  right.value = null;
  preview.value = null;
  joins.value = {};
  moved.value = null;
  reason.value = "";
  busy.value = false;
  problem.value = "";
  outdated.value = null;
  blank.value = false;
}

async function open(): Promise<void> {
  reset();
  await dialog.value?.open();
}
defineExpose({ open });

const title = computed(() => (outdated.value && !moved.value ? t("move.takenTitle") : t("move.title")));
const subtitle = computed(() => {
  if (moved.value) return props.client.name;
  return outdated.value ? t("move.title") : t("move.step", { name: props.client.name, step: String(step.value) });
});
const steps = computed(() => [t("move.stepClient"), t("move.stepSites"), t("move.stepCheck")]);
const overlaps = computed<MoveOverlap[]>(() => (step.value === 3 ? (preview.value?.overlaps ?? []) : []));

const chosenJoins = () => Object.entries(joins.value)
  .filter(([, choice]) => choice.join && choice.same)
  .map(([site_id, choice]) => ({ site_id, same_as: choice.same }));
const what = () => ({ duplicate_id: props.client.id, right_id: right.value?.id ?? "", joins: chosenJoins() });

/** Keeps what was chosen where it still works. Another site is never chosen in place of one that is gone. */
function choices(found: MovePreview): void {
  const there = new Set(found.right_sites.map((s) => s.id));
  joins.value = Object.fromEntries(found.sites.map((site) => {
    const before = joins.value[site.id];
    if (!before) {
      const same = site.same_name_as ?? found.right_sites[0]?.id ?? "";
      return [site.id, { join: Boolean(site.same_name_as), same }];
    }
    // Gone: the chosen site of the right client. Or "separate" was chosen and that name is now taken there.
    const lost = before.join === null || (before.join ? !there.has(before.same) : Boolean(site.same_name_as));
    if (lost) return [site.id, { join: null, same: "" }];
    return [site.id, { join: before.join, same: there.has(before.same) ? before.same : (found.right_sites[0]?.id ?? "") }];
  }));
}
const unchosen = computed(() => Object.values(joins.value).some((c) => c.join === null || (c.join && !c.same)));
// A reason is given for one destination: another client or site needs it written again.
watch(() => JSON.stringify([right.value?.id, chosenJoins().map((j) => `${j.site_id}>${j.same_as}`).sort()]), () => {
  reason.value = "";
  blank.value = false;
});
const siteOptions = (chosen: string) => [
  ...(chosen ? [] : [{ value: "", label: t("move.pickSite"), disabled: true }]),
  ...(preview.value?.right_sites ?? []).map((s) => ({ value: s.id, label: s.name })),
];

/** The server says this client was moved another way: its page says where to. */
async function movedElsewhere(mine: number): Promise<void> {
  let to: { id: string; name: string } | null | undefined;
  try {
    to = (await api.GET("/api/clients/{client_id}", { params: { path: { client_id: props.client.id } } })).data?.moved_to;
  } catch {
    // No answer: said below.
  }
  if (asked !== mine) return;
  busy.value = false;
  if (to) moved.value = to;
  else problem.value = t("move.alreadyMoved");
}

function openMoved(): void {
  const to = moved.value?.id;
  dialog.value?.close();
  if (to) void router.push({ name: route.name ?? undefined, params: { id: to } });
}

async function ask(then: 1 | 2 | 3, joined: boolean): Promise<void> {
  const mine = (asked += 1);
  busy.value = true;
  problem.value = "";
  let found: MovePreview | undefined;
  let why = t("move.loadFailed");
  let refusal: string | undefined;
  try {
    const { data, error, response } = await api.POST("/api/contracts/move-client/preview", {
      body: joined ? what() : { ...what(), joins: [] },
    });
    found = data;
    if (!data && response.status < 500) why = moveProblem(response.status, error);
    if (response.status === 422) refusal = (error as { detail?: string } | undefined)?.detail;
  } catch {
    // No answer: said below.
  }
  if (asked !== mine) return;
  if (refusal === "already moved differently") return movedElsewhere(mine);
  busy.value = false;
  if (!found) {
    if (refusal === "unknown site") outdated.value = t("move.taken"); // a chosen site is gone
    else problem.value = why;
    return;
  }
  outdated.value = null;
  if (found.done) {
    moved.value = { id: found.right.id, name: found.right.name };
    return;
  }
  preview.value = found;
  choices(found); // keeps what was chosen; a site added meanwhile gets its own
  if (then === 3 && unchosen.value) return; // a choice no longer works: stay on the sites
  if (step.value !== then) {
    step.value = then;
    await nextTick();
    body.value?.focus(); // the pressed button is gone
  }
}

function choose(client: Chosen): void {
  problem.value = "";
  if (client.archived) {
    problem.value = t("clientSearch.isArchived", { name: client.name });
    return;
  }
  right.value = client;
  preview.value = null;
  joins.value = {};
  void ask(1, false);
}

function change(): void {
  asked += 1;
  busy.value = false;
  problem.value = "";
  right.value = null;
  preview.value = null;
}

function back(): void {
  asked += 1;
  busy.value = false;
  problem.value = "";
  blank.value = false;
  step.value = step.value === 3 ? 2 : 1;
}

async function save(): Promise<void> {
  const found = preview.value;
  if (busy.value || !found) return;
  blank.value = !reason.value.trim();
  if (blank.value) {
    document.getElementById(`${id}-why`)?.focus();
    return;
  }
  const mine = (asked += 1);
  busy.value = true;
  problem.value = "";
  const { id: duplicate, name: from } = props.client;
  let now: string | undefined;
  let status = 0;
  let error: unknown;
  try {
    const answer = await api.POST("/api/contracts/move-client", {
      body: { ...what(), seen: found.seen, preview_id: found.preview_id, reason: reason.value.trim() },
    });
    now = answer.data?.client_id;
    status = answer.response.status;
    error = answer.error;
  } catch {
    // No answer. Pressing again is safe: the server does the same move only once.
  }
  if (now) { // also when the window was closed meanwhile: the move is made
    justMoved.value = {
      to: now,
      text: t("move.done", {
        name: from, sites: String(found.duplicate.sites), contacts: String(found.duplicate.contacts),
        lines: String(found.duplicate.product_lines), contracts: String(found.contracts.length),
        person: session.person?.name ?? "",
      }),
    };
    dialog.value?.close();
    // Not when the person has left this client's page meanwhile.
    if (route.params.id === duplicate) void router.push({ name: route.name ?? undefined, params: { id: now } });
    return;
  }
  if (asked !== mine) return;
  busy.value = false;
  const refusal = error as { detail?: string; saved_by?: string | null; overlaps?: MoveOverlap[] } | undefined;
  if (status === 422 && refusal?.detail === "already moved differently") {
    busy.value = true;
    await movedElsewhere(mine);
  } else if (status === 409) {
    outdated.value = refusal?.detail === "the day changed" ? t("move.dayChanged")
      : refusal?.saved_by ? t("move.takenBy", { name: refusal.saved_by }) : t("move.taken");
  } else if (status === 422 && (refusal?.detail === "unknown site" || refusal?.detail === "differs from the preview")) {
    outdated.value = t("move.taken");
  } else if (status === 422 && refusal?.overlaps?.length) {
    preview.value = { ...found, overlaps: refusal.overlaps };
  } else {
    problem.value = moveProblem(status, error);
  }
}

const facts = (sites: number, contracts: number, city: string | null) =>
  [city, t("move.facts", { sites: String(sites), contracts: String(contracts) })].filter(Boolean).join(" · ");
const cards = computed(() => {
  const found = preview.value;
  return found
    ? [
        { label: t("move.keep"), party: found.right, facts: facts(found.right.sites, found.right_contracts, found.right.city) },
        { label: t("move.archive"), party: found.duplicate,
          facts: facts(found.duplicate.sites, found.contracts.length, found.duplicate.city) },
      ]
    : [];
});

const moves = computed(() => {
  const found = preview.value;
  if (!found) return [];
  const joined = new Map(chosenJoins().map((j) => [j.site_id, j.same_as]));
  const added = found.sites.filter((s) => !joined.has(s.id)).map((s) => s.name).join(", ");
  const pairs = found.sites.filter((s) => joined.has(s.id)).map((s) => ({
    from: s.name, to: found.right_sites.find((other) => other.id === joined.get(s.id))?.name ?? "" }));
  const lines = String(found.duplicate.product_lines);
  const sites = added ? t("move.added", { names: added }) : pairs.length ? "" : t("move.none");
  return [
    { label: t("move.sites"), value: sites, pairs },
    { label: t("move.contacts"), value: String(found.duplicate.contacts) },
    { label: t("move.lines"), value: joined.size ? t("move.linesJoined", { count: lines }) : lines },
    { label: t("move.contracts"), value: found.contracts.join(", ") || t("move.none") },
    { label: t("move.named"),
      value: found.billed_to + found.bought_through > 0
        ? t("move.namedCounts", { billed: String(found.billed_to), bought: String(found.bought_through) })
        : t("move.none") },
    ...(found.tickets ? [{ label: t("move.tickets"), value: String(found.tickets) }] : []),
  ];
});

const overlapText = (found: MoveOverlap) =>
  t(new Set(found.covers.map((c) => c.client_name)).size > 1 ? "move.overlapBoth" : "move.overlapTwice",
    { site: found.site_name, product: found.product_name });
const coverDays = (cover: MoveOverlap["covers"][number]) =>
  cover.end_date
    ? t("move.span", { start: dateText(cover.start_date), end: dateText(cover.end_date) })
    : t("move.noEnd", { start: dateText(cover.start_date) });

const CARD = "min-w-0 flex-1 rounded-lg p-3";
const CHOICE = "flex flex-1 cursor-pointer items-start gap-2.5 rounded-lg border p-3";
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="move"
    :title="title"
    :text="subtitle"
    @closed="reset"
  >
    <div
      ref="body"
      tabindex="-1"
      class="outline-none"
      data-testid="move-client"
    >
      <NotSaved
        v-if="problem"
        :key="problem"
        class="mb-4"
        :title="t('move.notSaved')"
        :text="problem"
      />

      <template v-if="moved">
        <p
          role="status"
          class="break-words"
        >
          {{ t("move.already", { name: client.name, to: moved.name }) }}
        </p>
      </template>

      <template v-else-if="outdated">
        <NotSaved
          class="mb-3"
          :title="t('move.nothingSaved')"
          :text="outdated"
        />
        <p>{{ t("move.tryLatest") }}</p>
      </template>

      <template v-else>
        <ol
          class="mb-4 flex items-center gap-2 text-sm"
          :aria-label="t('move.steps')"
        >
          <li
            v-for="(name, i) in steps"
            :key="name"
            :aria-current="step === i + 1 ? 'step' : undefined"
            :class="['flex items-center gap-2', i > 0 ? 'flex-1' : '']"
          >
            <span
              v-if="i > 0"
              aria-hidden="true"
              :class="['h-0.5 flex-1', step > i ? 'bg-accent' : 'bg-fv-line']"
            />
            <span
              aria-hidden="true"
              :class="['grid size-6 shrink-0 place-items-center rounded-full font-semibold',
                       step === i + 1 ? 'btn-fill' : step > i + 1 ? 'bg-accent-soft text-accent-text' : 'border border-fv-line']"
            ><AppIcon
              v-if="step > i + 1"
              name="check"
            /><template v-else>{{ i + 1 }}</template></span>
            <span :class="step === i + 1 ? 'font-semibold text-accent-text' : 'text-ink-muted'">{{ name }}</span>
          </li>
        </ol>

        <template v-if="step === 1">
          <ClientSearchBox
            v-if="!right"
            focus
            :without="client.id"
            :label="t('move.which')"
            @choose="choose"
          />
          <div
            v-else
            class="flex flex-wrap items-center gap-3 rounded-lg border border-fv-line p-3"
          >
            <ClientInitials
              :id="right.id"
              :name="right.name"
            />
            <span class="min-w-0 flex-1">
              <bdi class="block break-words font-semibold text-ink-strong">{{ right.name }}</bdi>
              <span
                v-if="cards[0]"
                class="block text-sm text-ink-muted"
              >{{ cards[0].facts }}</span>
            </span>
            <button
              type="button"
              class="btn btn-link"
              @click="change"
            >
              {{ t("move.change") }}
            </button>
          </div>
        </template>

        <p
          v-if="right && !preview && busy"
          role="status"
          class="mt-3 text-sm text-ink-muted"
        >
          {{ t("move.loading") }}
        </p>
        <p
          v-else-if="right && !preview"
          class="mt-3"
        >
          <button
            type="button"
            class="link"
            @click="ask(1, false)"
          >
            {{ t("states.retry") }}
          </button>
        </p>

        <div
          v-if="(step === 1 || (step === 3 && !overlaps.length)) && preview"
          :class="['flex items-stretch gap-3', step === 1 ? 'mt-3' : '']"
        >
          <template
            v-for="(card, i) in cards"
            :key="card.label"
          >
            <span
              v-if="i > 0"
              aria-hidden="true"
              class="self-center text-lg text-ink-muted"
            >←</span>
            <div :class="[CARD, i === 0 ? 'border-2 border-success' : 'border border-dashed border-fv-line']">
              <p class="text-xs text-ink-muted">
                {{ card.label }}
              </p>
              <bdi class="block break-words font-semibold text-ink-strong">{{ card.party.name }}</bdi>
              <p class="text-sm text-ink-muted">
                {{ card.facts }}
              </p>
            </div>
          </template>
        </div>

        <template v-if="step === 2 && preview">
          <p
            v-if="!preview.sites.length"
            class="text-text"
          >
            {{ t("move.noSites", { name: client.name }) }}
          </p>
          <fieldset
            v-for="site in preview.sites"
            :key="site.id"
            class="mb-3 min-w-0 rounded-lg border border-fv-line px-3 pb-3 pt-1"
          >
            <legend class="px-1">
              <bdi class="font-semibold text-ink-strong">{{ site.name }}</bdi>
              <span class="ml-1.5 text-sm text-ink-muted">{{ site.products === 1
                ? t("move.oneProduct") : t("move.products", { count: String(site.products) }) }}</span>
            </legend>
            <p
              v-if="joins[site.id]!.join === null"
              role="alert"
              class="mb-2 text-sm font-semibold text-fv-area-danger-ink"
            >
              {{ t("move.chooseAgain") }}
            </p>
            <div class="flex items-stretch gap-2">
              <label :class="[CHOICE, joins[site.id]!.join === false ? 'border-accent bg-accent-soft' : 'border-fv-line']">
                <input
                  v-model="joins[site.id]!.join"
                  type="radio"
                  :name="`${id}-${site.id}`"
                  :value="false"
                  :disabled="Boolean(site.same_name_as)"
                  class="mt-1 accent-accent"
                >
                <span class="min-w-0">
                  <span class="block font-semibold text-ink-strong">{{ t("move.separate") }}</span>
                  <span class="block break-words text-sm text-ink-muted">{{ site.same_name_as
                    ? t("move.twoSites", { name: site.name }) : t("move.addedTo", { name: preview.right.name }) }}</span>
                </span>
              </label>
              <label
                v-if="preview.right_sites.length"
                :class="[CHOICE, joins[site.id]!.join ? 'border-accent bg-accent-soft' : 'border-fv-line']"
              >
                <input
                  v-model="joins[site.id]!.join"
                  type="radio"
                  :name="`${id}-${site.id}`"
                  :value="true"
                  class="mt-1 accent-accent"
                >
                <span class="font-semibold text-ink-strong">{{ t("move.same") }}</span>
              </label>
            </div>
            <div
              v-if="joins[site.id]!.join"
              class="mt-2"
            >
              <label
                :for="`${id}-same-${site.id}`"
                class="field-label"
              >{{ t("move.whichSite") }}</label>
              <SelectField
                :id="`${id}-same-${site.id}`"
                v-model="joins[site.id]!.same"
                :options="siteOptions(joins[site.id]!.same)"
              />
            </div>
          </fieldset>
        </template>

        <template v-if="overlaps.length">
          <NotSaved
            class="mb-3"
            :title="t('move.stopped')"
            :text="overlaps.map(overlapText).join(' ')"
          />
          <table class="w-full text-left text-text">
            <thead>
              <tr class="border-b border-fv-line">
                <th class="table-head pl-0">
                  {{ t("move.client") }}
                </th>
                <th class="table-head">
                  {{ t("move.contract") }}
                </th>
                <th class="table-head">
                  {{ t("move.cover") }}
                </th>
              </tr>
            </thead>
            <tbody>
              <template
                v-for="(found, i) in overlaps"
                :key="i"
              >
                <tr
                  v-for="(cover, j) in found.covers"
                  :key="j"
                  class="border-b border-fv-line"
                >
                  <td class="break-words py-2 pr-3">
                    <bdi>{{ cover.client_name }}</bdi>
                  </td>
                  <td class="px-3 py-2">
                    {{ cover.agreement_number ?? t("move.noContract") }}
                  </td>
                  <td class="px-3 py-2">
                    {{ coverDays(cover) }}
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
          <p class="mt-3">
            {{ t("move.endFirst") }}
          </p>
        </template>

        <template v-if="step === 3 && preview && !overlaps.length">
          <h3 class="mt-4 font-semibold text-ink-strong">
            {{ t("move.whatMoves") }}
          </h3>
          <dl class="mt-2 space-y-2">
            <div
              v-for="item in moves"
              :key="item.label"
              class="flex items-start gap-2.5"
            >
              <AppIcon
                name="check"
                class="mt-1 text-success"
              />
              <div class="min-w-0">
                <dt class="font-semibold text-ink-strong">
                  {{ item.label }}
                </dt>
                <dd class="break-words text-sm text-ink-muted">
                  {{ item.value }}
                  <span
                    v-for="pair in item.pairs"
                    :key="pair.from"
                    class="block"
                  >{{ t("move.joined") }} <bdi>{{ pair.from }}</bdi> → <bdi>{{ pair.to }}</bdi></span>
                </dd>
              </div>
            </div>
          </dl>
          <div class="mt-4 rounded-lg bg-accent-soft p-3 text-sm">
            <h3 class="font-semibold text-ink-strong">
              {{ t("move.next") }}
            </h3>
            <p>{{ t("move.nextArchived", { name: preview.duplicate.name }) }}</p>
            <p>{{ t("move.nextSearch", { name: preview.right.name }) }}</p>
            <p class="font-semibold">
              {{ t("move.noUndo") }}
            </p>
          </div>
          <div class="mt-4">
            <label
              :for="`${id}-why`"
              class="field-label"
            >{{ t("move.why") }} <span aria-hidden="true">*</span></label>
            <textarea
              :id="`${id}-why`"
              v-model="reason"
              rows="2"
              maxlength="2000"
              required
              dir="auto"
              :placeholder="t('move.whyHint')"
              :aria-invalid="blank && !reason.trim() ? 'true' : undefined"
              :aria-describedby="`${id}-why-help`"
              class="field"
            />
            <p
              v-if="blank && !reason.trim()"
              role="alert"
              class="mt-1 text-sm font-semibold text-fv-area-danger-ink"
            >
              {{ t("move.whyNeeded") }}
            </p>
            <p
              :id="`${id}-why-help`"
              class="mt-1 text-sm text-ink-muted"
            >
              {{ t("move.whyHelp") }}
            </p>
          </div>
        </template>
      </template>
    </div>

    <template #buttons>
      <template v-if="moved">
        <button
          type="button"
          class="btn btn-quiet"
          @click="dialog?.close()"
        >
          {{ t("move.close") }}
        </button>
        <button
          type="button"
          class="btn btn-fill"
          @click="openMoved"
        >
          {{ t("move.openRight", { name: moved.name }) }}
        </button>
      </template>
      <template v-else-if="outdated">
        <button
          type="button"
          class="btn btn-quiet"
          @click="dialog?.close()"
        >
          {{ t("move.close") }}
        </button>
        <button
          type="button"
          class="btn btn-fill"
          :disabled="busy"
          @click="ask(2, false)"
        >
          {{ t("move.latest") }}
        </button>
      </template>
      <template v-else>
        <button
          v-if="step > 1"
          type="button"
          class="btn btn-outline mr-auto"
          @click="back"
        >
          {{ t("move.back") }}
        </button>
        <button
          type="button"
          class="btn btn-quiet"
          @click="dialog?.close()"
        >
          {{ t("move.cancel") }}
        </button>
        <button
          v-if="step === 1"
          type="button"
          class="btn btn-fill"
          :disabled="!preview || busy"
          @click="ask(2, false)"
        >
          {{ t("move.nextSites") }}
        </button>
        <button
          v-else-if="step === 2"
          type="button"
          class="btn btn-fill"
          :disabled="!preview || busy || unchosen"
          @click="ask(3, true)"
        >
          {{ t("move.nextCheck") }}
        </button>
        <SaveButton
          v-else-if="!overlaps.length"
          primary
          :disabled="busy"
          @click="save"
        >
          {{ t("move.save") }}
        </SaveButton>
      </template>
    </template>
  </AppDialog>
</template>
