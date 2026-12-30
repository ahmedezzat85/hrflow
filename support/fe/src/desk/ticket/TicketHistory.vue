<script setup lang="ts">
// What happened to the ticket (TKT-4).
import { computed } from "vue";

import { t } from "@/i18n";

import { historyLines } from "./history";
import { moment, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage }>();
const lines = computed(() => historyLines(props.ticket));
</script>

<template>
  <section
    v-if="lines.length"
    class="card p-4"
    data-testid="ticket-history"
  >
    <h3 class="card-title mb-3">
      {{ t("ticketLife.historyTitle") }}
    </h3>
    <ol class="flex flex-col gap-3">
      <li
        v-for="line in lines"
        :key="line.id"
        class="text-md"
      >
        <p class="text-ink-strong">
          <bdi>{{ line.text }}</bdi>
        </p>
        <p
          v-if="line.note"
          class="whitespace-pre-line text-text wrap-anywhere"
        >
          <bdi>{{ line.note }}</bdi>
        </p>
        <p class="text-xs text-ink-muted">
          {{ moment(line.at) }}
        </p>
      </li>
    </ol>
  </section>
</template>
