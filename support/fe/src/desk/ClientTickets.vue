<script setup lang="ts">
// The "Tickets" box on a client's page (TKT-8), in both apps: what is not done. It asks the desk itself, and is put on
// the page only for a person with desk.ticket.read.
import { onMounted, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import DeskLink from "./DeskLink.vue";
import type { PlaceTicket } from "./placeTickets";
import { shortNumber } from "./ticket/number";
import TicketPill from "./TicketPill.vue";

const props = defineProps<{ clientId: string }>();
const id = useId();
const tickets = ref<PlaceTicket[] | null>(null);
const failed = ref(false);

const CELL = "block min-w-0 py-1 break-words md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const HEAD = "table-head first:pl-4 last:pr-4";
const LABEL = "block text-xs font-semibold text-ink-muted md:hidden";

let asked = 0;
async function read(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  const answer = await api.GET("/api/desk/clients/{client_id}/tickets", { params: { path: { client_id: props.clientId } } })
    .catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  tickets.value = answer.data?.tickets ?? null;
  failed.value = !answer.data;
}
watch(() => props.clientId, () => {
  tickets.value = null;
  void read();
});
onMounted(read);
</script>

<template>
  <section
    class="mt-5 card p-4"
    :aria-labelledby="id"
    data-testid="client-tickets"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <h3
        :id="id"
        class="card-title"
      >
        {{ t("placeTickets.heading") }}
      </h3>
      <DeskLink
        to="/?tab=open"
        class="link"
      >
        {{ t("placeTickets.allOpen") }}
      </DeskLink>
    </div>
    <p
      v-if="failed"
      role="alert"
      class="flex flex-wrap items-center gap-3"
    >
      {{ t("placeTickets.failed") }}
      <button
        type="button"
        class="link"
        @click="read"
      >
        {{ t("states.retry") }}
      </button>
    </p>
    <p
      v-else-if="tickets && !tickets.length"
      class="text-ink-muted"
    >
      {{ t("placeTickets.none") }}
    </p>
    <table
      v-else-if="tickets"
      role="table"
      :aria-labelledby="id"
      class="block w-full border-collapse md:table md:table-fixed"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            v-for="(head, i) in [t('placeTickets.ticket'), t('placeTickets.what'), t('placeTickets.site'),
                                 t('placeTickets.status')]"
            :key="head"
            role="columnheader"
            scope="col"
            :class="[HEAD, i === 1 ? 'w-2/5' : '']"
          >
            {{ head }}
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="ticket in tickets"
          :key="ticket.id"
          role="row"
          class="block border-t border-fv-line py-3 md:table-row md:border-t-0 md:py-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold']"
          >
            <DeskLink
              :to="`/tickets/${ticket.id}`"
              class="link"
            >
              {{ shortNumber(ticket.number) }}
            </DeskLink>
          </th>
          <td
            role="cell"
            :class="CELL"
          >
            <bdi>{{ ticket.title }}</bdi>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="LABEL"
            >{{ t("placeTickets.site") }}</span>
            <bdi>{{ ticket.site_name ?? t("client.notSet") }}</bdi>
          </td>
          <td
            role="cell"
            :class="CELL"
          >
            <TicketPill :ticket="ticket" />
          </td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
