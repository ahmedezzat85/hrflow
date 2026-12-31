<script setup lang="ts">
// One shared fault (OPS-3): how many clients it hits, its tickets and what the team wrote on them. Each ticket keeps
// its own client, clocks and report.
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import { useSession } from "@/shared/session";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { moment, span } from "../deadline";
import { shortNumber } from "../ticket/number";
import { TONES } from "../ticket/ticket";
import CauseReportDialog from "./CauseReportDialog.vue";
import { write, type FaultPage } from "./faults";
import UpdateAllDialog from "./UpdateAllDialog.vue";

const route = useRoute();
const session = useSession();
const may = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);
const fault = ref<FaultPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "failed">("loading");
const problem = ref("");
const removing = ref("");
const update = ref<InstanceType<typeof UpdateAllDialog> | null>(null);
const cause = ref<InstanceType<typeof CauseReportDialog> | null>(null);
let asked = 0;

/** `quiet`: read again after a change, without taking the page away. */
async function load(quiet = false): Promise<void> {
  const mine = ++asked;
  if (!quiet) state.value = "loading";
  const answer = await api.GET("/api/desk/faults/{fault_id}", {
    params: { path: { fault_id: String(route.params.id) } } }).catch(() => null);
  if (mine !== asked) return;
  if (answer?.data) {
    fault.value = answer.data;
    state.value = "ready";
  } else if (!quiet) state.value = answer?.response.status === 404 ? "missing" : "failed";
}
watch(() => route.params.id, (id) => id && void load(), { immediate: true });

async function remove(ticketId: string): Promise<void> {
  if (!fault.value) return;
  problem.value = "";
  const answer = await write(() => api.POST("/api/desk/faults/{fault_id}/tickets/{ticket_id}/remove", {
    params: { path: { fault_id: fault.value!.id, ticket_id: ticketId } } }));
  removing.value = "";
  if ("data" in answer) fault.value = answer.data;
  else problem.value = "problem" in answer ? answer.problem : t("faults.refused.failed");
}

const openFor = computed(() => {
  const found = fault.value;
  if (!found?.since) return "";
  const until = found.ended ? Date.parse(found.ended) : Date.now();
  return span(Math.max(0, Math.floor((until - Date.parse(found.since)) / 60_000)));
});

const cards = computed(() => fault.value ? [
  { label: t("faults.cards.clients"), value: String(fault.value.clients) },
  { label: t("faults.cards.working"),
    value: t("faults.cards.of", { count: String(fault.value.working), total: String(fault.value.tickets) }) },
  { label: t("faults.cards.openFor"), value: openFor.value || "–" },
  { label: t("faults.report.fix"), value: fault.value.fix || t("faults.cards.noFix") },
] : []);
</script>

<template>
  <LoadingState v-if="state === 'loading'" />
  <EmptyState
    v-else-if="state === 'missing'"
    :title="t('faults.missingTitle')"
    :text="t('faults.missingText')"
  />
  <ErrorState
    v-else-if="state === 'failed' || !fault"
    @retry="load()"
  />
  <article
    v-else
    class="flex flex-col gap-4"
    data-testid="fault-page"
  >
    <nav class="text-sm">
      <RouterLink
        class="link"
        :to="{ name: 'desk-faults' }"
      >
        {{ t("menu.faults") }}
      </RouterLink>
      <span class="text-ink-muted"> / {{ fault.number }}</span>
    </nav>
    <header class="flex flex-wrap items-start gap-3">
      <div class="min-w-0 grow">
        <h2 class="text-xl wrap-anywhere text-ink-strong">
          <bdi>{{ fault.title }}</bdi>
        </h2>
        <p class="text-md text-ink-muted">
          {{ [fault.number, fault.product_name, t("faults.leadIs", { name: fault.lead })].join(" · ") }}
        </p>
      </div>
      <SaveButton
        v-if="may"
        primary
        @click="update?.open()"
      >
        {{ t("faults.update.title") }}
      </SaveButton>
      <button
        type="button"
        class="btn btn-outline"
        @click="cause?.open()"
      >
        {{ t(may ? "faults.cause.write" : "faults.cause.read") }}
      </button>
    </header>
    <NotSaved
      v-if="problem"
      :key="problem"
      :title="t('ticketLife.notSaved')"
      :text="problem"
    />
    <dl class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <div
        v-for="card in cards"
        :key="card.label"
        class="card min-w-0 p-4"
      >
        <dt class="text-sm text-ink-muted">
          {{ card.label }}
        </dt>
        <dd class="line-clamp-3 font-semibold text-ink-strong wrap-anywhere">
          {{ card.value }}
        </dd>
      </div>
    </dl>
    <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <section class="card overflow-x-auto">
        <p
          v-if="!fault.ticket_list.length"
          class="p-4 text-md text-ink-muted"
        >
          {{ t("faults.noTickets") }}
        </p>
        <table
          v-else
          class="w-full min-w-[34rem] text-left text-text"
        >
          <thead>
            <tr class="border-b border-fv-line text-sm text-ink-muted">
              <th
                v-for="column in (['ticket', 'client', 'state', 'last'] as const)"
                :key="column"
                scope="col"
                class="px-3 py-2 font-semibold"
              >
                {{ t(`faults.ticketColumns.${column}`) }}
              </th>
              <th
                v-if="may"
                scope="col"
              >
                <span class="sr-only">{{ t("faults.remove") }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="one in fault.ticket_list"
              :key="one.id"
              class="border-b border-fv-line last:border-0"
            >
              <td class="px-3 py-3 whitespace-nowrap">
                <RouterLink
                  class="link font-semibold"
                  :to="{ name: 'desk-ticket', params: { id: one.id } }"
                >
                  {{ shortNumber(one.number) }}
                </RouterLink>
              </td>
              <td class="px-3 py-3">
                <bdi class="block font-semibold text-ink-strong wrap-anywhere">{{ one.client }}</bdi>
                <bdi class="text-sm text-ink-muted wrap-anywhere">{{ one.site }}</bdi>
              </td>
              <td class="px-3 py-3">
                <span
                  :class="['pill', one.status === 'resolved' || one.status === 'closed' ? TONES.success
                    : one.status === 'waiting' ? TONES.warning : TONES.info]"
                >{{ t(`ticket.status.${one.status}` as TextKey) }}</span>
              </td>
              <td class="px-3 py-3 whitespace-nowrap">
                {{ one.last_reply_at ? moment(one.last_reply_at) : t("faults.notReplied") }}
              </td>
              <td
                v-if="may"
                class="px-3 py-3 text-right whitespace-nowrap"
              >
                <button
                  type="button"
                  :class="['btn', removing === one.id ? 'btn-outline' : 'btn-quiet']"
                  :aria-label="t(removing === one.id ? 'faults.removeSureOf' : 'faults.removeOf',
                                 { number: shortNumber(one.number) })"
                  @click="removing === one.id ? remove(one.id) : (removing = one.id)"
                  @blur="removing = ''"
                >
                  {{ t(removing === one.id ? "faults.removeSure" : "faults.remove") }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
      <aside
        class="card flex min-w-0 flex-col gap-3 p-4"
        data-testid="team-notes"
      >
        <h3 class="card-title">
          {{ t("faults.notes") }}
        </h3>
        <p class="text-xs text-ink-muted">
          {{ t("faults.notesAbout") }}
        </p>
        <p
          v-if="!fault.notes.length"
          class="text-md text-ink-muted"
        >
          {{ t("faults.noNotes") }}
        </p>
        <div
          v-for="note in fault.notes"
          :key="note.id"
          class="rounded-lg border border-dashed border-warning bg-warning-soft p-3"
        >
          <p class="text-xs font-semibold text-warning">
            {{ t("faults.internal") }}
          </p>
          <p class="text-sm text-ink-muted">
            <bdi class="font-semibold text-ink-strong">{{ note.by }}</bdi>
            · {{ shortNumber(note.ticket_number) }} · {{ moment(note.at) }}
          </p>
          <p class="text-md whitespace-pre-line wrap-anywhere">
            <bdi>{{ note.text }}</bdi>
          </p>
        </div>
      </aside>
    </div>
    <UpdateAllDialog
      v-if="may"
      ref="update"
      :fault="fault"
      @saved="load(true)"
    />
    <CauseReportDialog
      ref="cause"
      :fault="fault"
      @saved="fault = $event"
      @changed="load(true)"
    />
  </article>
</template>
