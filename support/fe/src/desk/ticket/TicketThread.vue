<script setup lang="ts">
// What happened, and the start of the ticket's history. The conversation and the team discussion come with TKT-5.
import { t } from "@/i18n";

import { moment, shown, type TicketPage } from "./ticket";

defineProps<{ ticket: TicketPage }>();
</script>

<template>
  <div class="flex min-w-0 flex-col gap-3">
    <section
      v-if="ticket.description"
      class="card p-4"
    >
      <h3 class="card-title mb-2">
        {{ t("ticket.happened") }}
      </h3>
      <p
        class="text-base whitespace-pre-wrap wrap-anywhere"
        dir="auto"
        data-testid="ticket-description"
        v-text="ticket.description"
      />
    </section>
    <p class="flex flex-wrap justify-between gap-2 px-1 text-sm text-text">
      <span>{{ t("ticket.openedLine", { name: ticket.created_by ?? t("ticket.someone"), cover: shown(ticket.cover).label.toLowerCase() }) }}</span>
      <time :datetime="ticket.created_at">{{ moment(ticket.created_at) }}</time>
    </p>
  </div>
</template>
