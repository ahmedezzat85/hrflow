<script setup lang="ts">
// Covered? May work start? Why? The answer is the one kept with the ticket.
import { computed } from "vue";

import type { Shown } from "@/clients/cover";
import { t } from "@/i18n";

import CoverMark from "./CoverMark.vue";
import { standing, type Offers } from "./offers";
import { mayStart, shown, TONES, why, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage; offers?: Offers | null }>();
const cover = computed(() => shown(props.ticket.cover));
const start = computed<Shown>(() => {
  const may = mayStart(props.ticket.cover, props.ticket.priority);
  const price = standing(props.offers ?? null);
  if (may === "price" && price?.started) {
    return { label: t("ticket.yes"), detail: t("price.startPaid"), tone: "success", icon: "check" };
  }
  if (may === "price") {
    const detail = price === null ? "ticket.notePrice"
      : price.state === "sent" ? "price.startNotAccepted" : "price.startUnpaid";
    return { label: t("ticket.notYet"), detail: t(detail), tone: "warning", icon: "clock" };
  }
  return { label: t("ticket.yes"), detail: t(may === "critical" ? "ticket.noteCritical" : "ticket.noteNow"),
    tone: "success", icon: "check" };
});
</script>

<template>
  <section
    class="card grid overflow-hidden md:grid-cols-[1fr_1fr_2fr]"
    data-testid="cover-band"
  >
    <div :class="['p-4', TONES[cover.tone]]">
      <h3 class="mb-1 text-sm">
        {{ t("ticket.coveredQ") }}
      </h3>
      <CoverMark
        :cover="cover"
        detail
      />
      <a
        v-if="ticket.cover.agreement_id"
        class="link text-sm"
        :href="`/contracts/contracts/${ticket.cover.agreement_id}`"
      >{{ t("ticket.openContract", { number: ticket.cover.agreement_number ?? "" }) }}</a>
    </div>
    <div :class="['p-4', TONES[start.tone]]">
      <h3 class="mb-1 text-sm">
        {{ t("ticket.startQ") }}
      </h3>
      <CoverMark
        :cover="start"
        detail
      />
    </div>
    <div class="p-4">
      <h3 class="mb-1 text-sm">
        {{ t("ticket.whyQ") }}
      </h3>
      <p class="text-md">
        {{ why(ticket.cover, ticket.priority) }}
      </p>
    </div>
  </section>
</template>
