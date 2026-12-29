<script setup lang="ts">
// What an import left waiting for a manager (CON-9b): a grace, or free cover without a contract. The window says for
// each line what accepting gives and what refusing does. Both need a reason. When what was shown has changed (409)
// nothing is stored: the list is read again and the person answers what it says now.
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { dateText } from "@/clients/products";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";

type Request = components["schemas"]["Waiting"];
type Line = components["schemas"]["Line"];

const emit = defineEmits<{ count: [number] }>();

const requests = ref<Request[] | null>(null);
const failed = ref(false);
const done = ref("");
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const chosen = ref<Request | null>(null);
const reason = ref("");
const problem = ref("");
const busy = ref(false);
const gone = ref(false); // answered or withdrawn meanwhile: nothing left to press
let asked = 0;
let opened = 0;

function show(found: Request[]): void {
  requests.value = found;
  emit("count", found.length);
}

async function read(): Promise<boolean> {
  const mine = ++asked;
  failed.value = false;
  let found: Request[] | undefined;
  try {
    found = (await api.GET("/api/requests")).data?.requests;
  } catch {
    found = undefined;
  }
  if (mine !== asked) return false;
  if (found) show(found);
  else failed.value = true;
  return !!found;
}
onMounted(read);

const kindText = (one: Request) => t(`imported.kind.${one.kind === "grace" ? "grace" : "free"}`);
const linesText = (one: Request) =>
  (one.lines.length === 1 ? t("imported.oneLine") : t("imported.lines", { count: String(one.lines.length) }));
const about = (one: Request) => [linesText(one), one.number, one.client_name].filter(Boolean).join(" · ");
const askedBy = (one: Request) =>
  (one.by ? t("imported.askedBy", { name: one.by, date: dateText(one.at.slice(0, 10)) })
    : t("imported.askedOn", { date: dateText(one.at.slice(0, 10)) }));

function given(line: Line): string {
  if (line.no_days) return t("imported.noDays");
  if (!line.end_date) return t("imported.from", { from: dateText(line.start_date) });
  return t("imported.fromTo", { from: dateText(line.start_date), to: dateText(line.end_date) });
}

function ofTerm(line: Line): string {
  const term = line.term;
  if (!term) return "";
  const dates = { from: dateText(term.start_date), to: dateText(term.end_date) };
  if (term.if_refused === "kept") return t("imported.term.kept", dates);
  if (term.if_refused === "cancelled") return t("imported.term.cancelled", dates);
  return t("imported.term.noChange", dates);
}

const outOfDate = computed(() => chosen.value?.out_of_date ?? false);

async function open(one: Request): Promise<void> {
  opened += 1;
  chosen.value = one;
  reason.value = "";
  problem.value = "";
  busy.value = false;
  gone.value = false;
  done.value = "";
  await dialog.value?.open();
}

/** After a refused save: the window shows the request as it is now. */
async function again(turn: number, why: string): Promise<void> {
  const loaded = await read();
  if (turn !== opened) return;
  const now = requests.value?.find((one) => one.id === chosen.value?.id);
  if (!loaded) problem.value = t("imported.problem.failed");
  else if (!now) {
    gone.value = true;
    problem.value = t("imported.problem.gone");
  } else {
    chosen.value = now;
    problem.value = why;
  }
}

async function answer(what: "accept" | "refuse"): Promise<void> {
  const one = chosen.value;
  if (!one || busy.value || gone.value) return;
  problem.value = "";
  if (!reason.value.trim()) {
    problem.value = t("imported.problem.reasonNeeded");
    return;
  }
  const turn = opened;
  busy.value = true;
  try {
    const { data, response } = await api.POST(`/api/requests/{request_id}/${what}`, {
      params: { path: { request_id: one.id } },
      body: { version: one.version, seen: one.seen, reason: reason.value },
    });
    if (data) {
      asked += 1; // an older read, arriving late, must not bring the answered request back
      show(data.requests);
      done.value = t(`imported.done.${what}`, { client: one.client_name });
      busy.value = false; // a locked window would open again
      dialog.value?.close();
      return;
    }
    if (turn !== opened) return;
    if (response.status === 409) await again(turn, t("imported.problem.changed"));
    else if (response.status === 422) await again(turn, t("imported.problem.refused"));
    else if (response.status === 404) await again(turn, t("imported.problem.failed"));
    else problem.value = t(response.status === 403 ? "imported.problem.notAllowed" : "imported.problem.failed");
  } catch {
    if (turn === opened) problem.value = t("imported.problem.failed");
  } finally {
    if (turn === opened) busy.value = false;
  }
}
</script>

<template>
  <div aria-live="polite">
    <p
      v-if="done"
      class="mb-4 rounded-xl bg-fv-area-teal-bg p-4 font-semibold text-fv-area-teal-ink wrap-anywhere"
    >
      {{ done }}
    </p>
  </div>
  <ErrorState
    v-if="failed"
    @retry="read()"
  />
  <section
    v-else-if="requests?.length"
    class="mb-6"
    aria-labelledby="imported-heading"
  >
    <h2
      id="imported-heading"
      class="mb-2 text-lg"
    >
      {{ t("imported.heading") }}
    </h2>
    <ul class="card divide-y divide-fv-line">
      <li
        v-for="one in requests"
        :key="one.id"
        class="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3"
      >
        <div class="min-w-0 basis-64 grow">
          <RouterLink
            :to="one.agreement_id ? { name: 'contracts-contract', params: { id: one.agreement_id } }
              : { name: 'contracts-client', params: { id: one.client_id } }"
            class="link font-semibold wrap-anywhere"
          >
            <bdi>{{ one.client_name }}</bdi>
          </RouterLink>
          <p class="text-sm text-ink-muted">
            {{ [one.number, linesText(one)].filter(Boolean).join(" · ") }}
          </p>
        </div>
        <div class="min-w-0 basis-64 grow">
          <p class="font-semibold text-ink-label">
            {{ kindText(one) }}
          </p>
          <p class="text-sm text-ink-muted wrap-anywhere">
            {{ askedBy(one) }}
          </p>
        </div>
        <button
          type="button"
          class="btn btn-outline btn-row ml-auto"
          :aria-label="t('imported.answerFor', { client: one.client_name })"
          @click="open(one)"
        >
          {{ t("imported.answer") }}
        </button>
      </li>
    </ul>
  </section>

  <AppDialog
    ref="dialog"
    :title="t('imported.title')"
    :text="chosen ? about(chosen) : ''"
    icon="warning"
    :locked="busy"
    data-testid="imported-dialog"
  >
    <fieldset
      v-if="chosen"
      :disabled="busy"
      class="flex min-w-0 flex-col gap-4"
    >
      <NotSaved
        v-if="problem"
        :title="t('imported.problem.title')"
        :text="problem"
      />
      <div class="rounded-lg bg-fv-area-ochre-bg p-3 wrap-anywhere">
        <p class="text-sm">
          {{ askedBy(chosen) }} · {{ kindText(chosen) }}
        </p>
        <p class="font-semibold text-ink-strong">
          “<bdi>{{ chosen.reason }}</bdi>”
        </p>
      </div>
      <p
        v-if="outOfDate"
        class="font-semibold text-danger"
      >
        {{ t("imported.outOfDate") }}
      </p>
      <ul
        class="divide-y divide-fv-line rounded-lg border border-fv-line"
        :aria-label="t('imported.cover')"
      >
        <li
          v-for="(line, i) in chosen.lines"
          :key="i"
          class="p-3 wrap-anywhere"
        >
          <p class="font-semibold text-ink-strong">
            <bdi>{{ line.site_name }}</bdi> · <bdi>{{ line.product_name }}</bdi>
          </p>
          <p>{{ given(line) }}</p>
          <p
            v-if="line.term"
            class="text-sm text-ink-muted"
          >
            {{ ofTerm(line) }}
          </p>
        </li>
      </ul>
      <div>
        <label
          for="imported-reason"
          class="field-label"
        >{{ t("imported.reason") }}</label>
        <textarea
          id="imported-reason"
          v-model="reason"
          class="field w-full"
          rows="2"
          maxlength="2000"
          required
          aria-describedby="imported-reason-note"
        />
        <p
          id="imported-reason-note"
          class="text-sm text-ink-muted"
        >
          {{ t("imported.reasonNote") }}
        </p>
      </div>
      <div class="rounded-lg bg-brand-wash p-3 text-sm">
        <p class="font-semibold text-ink-strong">
          {{ t("imported.next") }}
        </p>
        <p v-if="!outOfDate">
          {{ t("imported.nextAccept") }}
        </p>
        <p>{{ t("imported.nextRefuse") }}</p>
      </div>
    </fieldset>

    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="busy"
        @click="dialog?.close()"
      >
        {{ t("imported.cancel") }}
      </button>
      <SaveButton
        :disabled="busy || gone"
        @click="answer('refuse')"
      >
        {{ t("imported.refuse") }}
      </SaveButton>
      <SaveButton
        primary
        :disabled="busy || gone || outOfDate"
        @click="answer('accept')"
      >
        {{ t("imported.accept") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
