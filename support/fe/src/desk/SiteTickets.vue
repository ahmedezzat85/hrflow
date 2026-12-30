<script setup lang="ts">
// The "Support" tab of a site's pane (TKT-8): every ticket of the site. Tickets are only read here.
import { longDate } from "@/clients/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import DeskLink from "./DeskLink.vue";
import type { PlaceTicket } from "./placeTickets";
import { shortNumber } from "./ticket/number";
import TicketPill from "./TicketPill.vue";

defineProps<{
  tickets: PlaceTicket[] | null;
  failed: boolean;
  /** Where "New ticket" goes, or "" for a person who may not open one here. */
  newTicket: string;
}>();
defineEmits<{ retry: [] }>();
</script>

<template>
  <div data-testid="site-tickets">
    <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h3 class="font-semibold text-ink-strong">
        {{ t("placeTickets.siteHeading") }}
      </h3>
      <DeskLink
        v-if="newTicket"
        :to="newTicket"
        class="btn btn-fill"
      >
        <AppIcon name="plus" />
        {{ t("menu.newTicket") }}
      </DeskLink>
    </div>
    <ErrorState
      v-if="failed"
      @retry="$emit('retry')"
    />
    <LoadingState v-else-if="!tickets" />
    <div
      v-else-if="!tickets.length"
      class="card border-dashed p-4"
    >
      <p class="font-semibold text-ink-strong">
        {{ t("placeTickets.emptyTitle") }}
      </p>
      <p class="text-sm text-ink-muted">
        {{ t("placeTickets.emptyText") }}
      </p>
    </div>
    <ul
      v-else
      class="grid gap-2"
    >
      <li
        v-for="ticket in tickets"
        :key="ticket.id"
        class="card grid gap-1 p-3 wrap-anywhere"
      >
        <p class="flex flex-wrap items-center justify-between gap-2">
          <DeskLink
            :to="`/tickets/${ticket.id}`"
            class="link font-semibold"
          >
            {{ shortNumber(ticket.number) }}
          </DeskLink>
          <TicketPill
            :ticket="ticket"
            priority
          />
        </p>
        <p class="font-semibold text-ink-strong">
          <bdi>{{ ticket.title }}</bdi>
        </p>
        <p class="text-sm text-ink-muted">
          <template v-if="ticket.product_name">
            <bdi>{{ ticket.product_name }}</bdi> ·
          </template>
          {{ t("placeTickets.openedOn", { date: longDate(ticket.created_at) }) }}
        </p>
      </li>
    </ul>
    <p class="mt-3 text-sm text-ink-muted">
      {{ t("placeTickets.readOnly") }}
    </p>
  </div>
</template>
