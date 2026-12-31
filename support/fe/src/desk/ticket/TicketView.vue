<script setup lang="ts">
// One ticket (TKT-1): what was logged and the cover answer as it was given. Its parts are components of their own, so
// later stories add to one without touching the others.
import { onBeforeUnmount, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { readTicket } from "../notices/notices";
import CoverBand from "./CoverBand.vue";
import { useTicketOffers } from "./offers";
import TicketClocks from "./TicketClocks.vue";
import TicketAround from "./TicketAround.vue";
import TicketHistory from "./TicketHistory.vue";
import TicketMoney from "./TicketMoney.vue";
import TicketSessions from "./TicketSessions.vue";
import type { TicketPage } from "./ticket";
import TicketDetails from "./TicketDetails.vue";
import TicketHeader from "./TicketHeader.vue";
import TicketPrice from "./TicketPrice.vue";
import TicketThread from "./TicketThread.vue";

const route = useRoute();
const ticket = ref<TicketPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "failed">("loading");
const thread = ref(0); // counts up when the discussion must be read again
let asked: AbortController | null = null;
const { offers } = useTicketOffers(() => ticket.value, () => thread.value);

async function load(): Promise<void> {
  asked?.abort();
  const mine = (asked = new AbortController());
  state.value = "loading";
  try {
    const { data, response } = await api.GET("/api/desk/tickets/{ticket_id}", {
      params: { path: { ticket_id: String(route.params.id) } }, signal: mine.signal });
    if (asked !== mine) return;
    ticket.value = data ?? null;
    state.value = data ? "ready" : response.status === 404 ? "missing" : "failed";
    if (data) void readTicket(data.id);
  } catch {
    if (asked === mine) state.value = "failed";
  }
}
// After a step, or when someone else saved first: read again without taking the page away, so drafts stay.
async function reload(): Promise<void> {
  const id = String(route.params.id);
  try {
    const { data } = await api.GET("/api/desk/tickets/{ticket_id}", { params: { path: { ticket_id: id } } });
    if (data && data.id === String(route.params.id)) ticket.value = data;
  } catch {
    // The page stays as it was.
  }
}
// A session ends with a team note, so the discussion is read again too.
async function sessionSaved(): Promise<void> {
  await reload();
  thread.value += 1;
}
watch(() => route.params.id, (id) => id && void load(), { immediate: true });
onBeforeUnmount(() => asked?.abort());
</script>

<template>
  <LoadingState v-if="state === 'loading'" />
  <EmptyState
    v-else-if="state === 'missing'"
    :title="t('ticket.missingTitle')"
    :text="t('ticket.missingText')"
  />
  <ErrorState
    v-else-if="state === 'failed' || !ticket"
    @retry="load"
  />
  <article
    v-else
    class="flex flex-col gap-4"
    data-testid="ticket-page"
  >
    <TicketHeader :ticket="ticket" />
    <TicketSessions
      :key="ticket.id"
      :ticket="ticket"
      @saved="ticket = $event"
      @changed="sessionSaved"
    />
    <TicketPrice
      v-if="offers"
      :key="ticket.id"
      :ticket="ticket"
      :offers="offers"
      @saved="sessionSaved"
    />
    <TicketMoney
      v-if="offers"
      :key="`money-${ticket.id}`"
      :ticket="ticket"
      :offers="offers"
      @saved="sessionSaved"
    />
    <CoverBand
      :ticket="ticket"
      :offers="offers"
    />
    <TicketClocks :ticket="ticket" />
    <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div class="flex min-w-0 flex-col gap-4">
        <TicketThread
          :ticket="ticket"
          :refresh="thread"
          @changed="reload"
        />
        <TicketHistory :ticket="ticket" />
      </div>
      <div class="flex min-w-0 flex-col gap-4">
        <TicketAround :ticket="ticket" />
        <TicketDetails :ticket="ticket" />
      </div>
    </div>
  </article>
</template>
