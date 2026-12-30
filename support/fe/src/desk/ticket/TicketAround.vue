<script setup lang="ts">
// Beside the ticket (TKT-4): the system at this site and the earlier tickets there. No connection details here.
import { RouterLink } from "vue-router";

import { t, type TextKey } from "@/i18n";

import { TONES, type TicketPage } from "./ticket";

defineProps<{ ticket: TicketPage }>();
const day = (iso: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" }).format(new Date(iso));
const stands = (one: TicketPage["around"]["earlier"][number]) => one.close_reason
  ? t("ticketLife.earlierClosed", { reason: t(`ticketLife.reasons.${one.close_reason}` as TextKey), day: day(one.since) })
  : t(`ticket.status.${one.status}` as TextKey);
</script>

<template>
  <section
    v-if="ticket.around.systems.length"
    class="card p-4"
    data-testid="ticket-system"
  >
    <h3 class="card-title mb-3">
      {{ t("ticketLife.systemHere") }}
    </h3>
    <div
      v-for="(system, i) in ticket.around.systems"
      :key="i"
      class="mb-2 text-md"
    >
      <p class="font-semibold text-ink-strong">
        <bdi>{{ system.name ? `${system.product_name} · ${system.name}` : system.product_name }}</bdi>
      </p>
      <p class="flex flex-wrap items-center gap-2">
        <span>{{ system.number ?? t("ticketLife.versionUnknown") }}</span>
        <span
          v-if="system.behind !== null"
          :class="['pill', system.behind ? TONES.warning : TONES.success]"
        >{{ t(system.behind ? "ticketLife.behind" : "ticketLife.current") }}</span>
        <span
          v-if="system.behind"
          class="text-sm text-ink-muted"
        >{{ t("ticketLife.currentIs", { number: system.current_number ?? "" }) }}</span>
      </p>
    </div>
    <RouterLink
      class="link text-sm"
      :to="{ name: 'desk-sites' }"
    >
      {{ t("ticketLife.openSites") }}
    </RouterLink>
  </section>
  <section
    v-if="ticket.around.earlier.length || ticket.around.linked_to"
    class="card order-1 p-4"
    data-testid="earlier-tickets"
  >
    <h3 class="card-title mb-3">
      {{ t("ticketLife.earlier") }}
    </h3>
    <p
      v-if="ticket.around.linked_to"
      class="mb-2 text-md"
    >
      <RouterLink
        class="link"
        :to="{ name: 'desk-ticket', params: { id: ticket.around.linked_to.id } }"
      >
        {{ t("ticketLife.follows", { number: ticket.around.linked_to.number }) }}
      </RouterLink>
    </p>
    <ul class="flex flex-col gap-2">
      <li
        v-for="one in ticket.around.earlier"
        :key="one.id"
        class="text-md"
      >
        <RouterLink
          class="link"
          :to="{ name: 'desk-ticket', params: { id: one.id } }"
        >
          {{ one.number }}
        </RouterLink>
        <bdi class="ms-2 wrap-anywhere">{{ one.title }}</bdi>
        <p class="text-xs text-ink-muted">
          {{ stands(one) }}
        </p>
      </li>
    </ul>
  </section>
</template>
