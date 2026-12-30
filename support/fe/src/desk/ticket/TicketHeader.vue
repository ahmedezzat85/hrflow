<script setup lang="ts">
// The top of a ticket: number, title, whose it is and where it stands. Its actions are TicketActions (TKT-4).
import { computed } from "vue";
import { RouterLink } from "vue-router";

import ClientInitials from "@/clients/ClientInitials.vue";
import { t, type TextKey } from "@/i18n";
import { useSession } from "@/shared/session";

import { placeIn } from "./list";
import { TONES, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage }>();
const session = useSession();
const mayOpenClient = computed(() => session.person?.permissions.has("contracts.client.read") ?? false);
const word = (group: string, value: string) => t(`ticket.${group}.${value}` as TextKey);
const place = computed(() => placeIn(props.ticket.id));
const urgency = computed(() => TONES[props.ticket.priority === "critical" ? "danger"
  : props.ticket.priority === "high" ? "warning" : "info"]);
</script>

<template>
  <header class="flex flex-col gap-2">
    <p class="flex flex-wrap items-center gap-3">
      <RouterLink
        class="btn btn-outline"
        :to="{ name: 'desk-home' }"
      >
        {{ t("ticket.back") }}
      </RouterLink>
      <span
        class="font-head text-lg font-bold text-ink-strong"
        data-testid="ticket-number"
      >{{ ticket.number }}</span>
      <span
        v-if="place"
        class="ms-auto flex items-center gap-2 text-sm text-ink-muted"
        data-testid="ticket-place"
      >
        <RouterLink
          v-if="place.previous"
          class="btn btn-outline"
          :to="{ name: 'desk-ticket', params: { id: place.previous } }"
        >{{ t("ticketLife.previous") }}</RouterLink>
        <span>{{ t("ticketLife.place", { at: String(place.at), total: String(place.total), list: place.label }) }}</span>
        <RouterLink
          v-if="place.next"
          class="btn btn-outline"
          :to="{ name: 'desk-ticket', params: { id: place.next } }"
        >{{ t("ticketLife.next") }}</RouterLink>
      </span>
    </p>
    <h2 class="text-xl wrap-anywhere">
      <bdi>{{ ticket.title }}</bdi>
    </h2>
    <p class="flex flex-wrap items-center gap-2 text-md text-text">
      <template v-if="ticket.client">
        <ClientInitials
          :id="ticket.client.id"
          :name="ticket.client.name"
        />
        <RouterLink
          v-if="mayOpenClient"
          class="link"
          :to="{ name: 'desk-client', params: { id: ticket.client.id } }"
        >
          <bdi>{{ ticket.client.name }}</bdi>
        </RouterLink>
        <bdi v-else>{{ ticket.client.name }}</bdi>
      </template>
      <template v-if="ticket.site">
        <span aria-hidden="true">·</span><bdi>{{ ticket.site.name }}</bdi>
      </template>
      <span aria-hidden="true">·</span>
      <bdi>{{ ticket.product_name ?? t("ticket.productToConfirm") }}</bdi>
    </p>
    <p class="flex flex-wrap items-center gap-2 text-sm text-text">
      <span
        class="pill border border-fv-line bg-surface text-accent-text"
        data-testid="ticket-status"
      >{{ word("status", ticket.status) }}<template v-if="ticket.status === 'waiting' && ticket.around.wait_reason">
        · {{ t(`ticketLife.waits.${ticket.around.wait_reason}` as TextKey) }}
      </template></span>
      <span data-testid="ticket-owner">{{ ticket.around.owner
        ? t("ticketLife.assignedTo", { name: ticket.around.owner.name }) : t("ticketLife.unassigned") }}</span>
      <span :class="['pill', urgency]">{{ word("priorities", ticket.priority) }}</span>
      <span>{{ t("ticket.kindCame", { kind: word("kinds", ticket.work_kind), came: word("came", ticket.came_by).toLowerCase() }) }}</span>
    </p>
  </header>
</template>
