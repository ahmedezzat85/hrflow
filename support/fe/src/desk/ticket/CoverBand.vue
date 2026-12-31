<script setup lang="ts">
// Covered? May work start? Why? The answer is the one kept with the ticket.
import { computed } from "vue";

import type { Shown } from "@/clients/cover";
import { t } from "@/i18n";

import CoverMark from "./CoverMark.vue";
import { money, standing, type Offers } from "./offers";
import { mayStart, shown, TONES, why, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage; offers?: Offers | null }>();
const cover = computed(() => shown(props.ticket.cover));
const start = computed<Shown>(() => {
  const may = mayStart(props.ticket.cover, props.ticket.priority);
  const price = standing(props.offers ?? null);
  const reversed = props.offers?.charges.find((c) => c.unpaid && c.reversed_at);
  if (props.offers?.held) {
    return { label: t("ticket.notYet"), detail: t("money.start.paused"), tone: "warning", icon: "clock" };
  }
  if (reversed && !reversed.choice) {
    return { label: t("money.start.decide"), detail: t("money.start.mustChoose"), tone: "warning", icon: "clock" };
  }
  if (may === "price" && price?.early) {
    return { label: t("ticket.yes"), detail: t(price.early === "release" ? "money.start.released" : "money.start.trusted"),
      tone: "success", icon: "check" };
  }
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
/** "Paid?", only of work that needs a price. */
const paid = computed<Shown | null>(() => {
  if (!props.offers) return null;
  const owed = props.offers.charges.find((c) => c.unpaid && (c.reversed_at || !c.offer_id));
  if (owed?.reversed_at) {
    const amount = owed.amount && owed.currency ? money(owed.amount, owed.currency) : "";
    return { label: t("money.paid.reversed"), detail: amount ? t("money.paid.owedAgain", { amount }) : "",
      tone: "danger", icon: "close" };
  }
  if (owed) {
    return { label: t("money.toBePriced"), detail: t("price.paid.nothingAsked"), tone: "warning", icon: "clock" };
  }
  if (mayStart(props.ticket.cover, props.ticket.priority) !== "price") return null;
  const price = standing(props.offers);
  if (price === null) {
    return { label: t("price.paid.notPriced"), detail: t("price.paid.nothingAsked"), tone: "warning", icon: "clock" };
  }
  if (price.state === "sent") {
    return { label: t("ticket.notYet"), detail: t("price.paid.untilAccepted"), tone: "warning", icon: "clock" };
  }
  if ((price.started && !price.early) || price.money === "paid") {
    return { label: t("price.money.paid"), detail: price.amount && price.currency
      ? money(price.amount, price.currency) : "", tone: "success", icon: "check" };
  }
  const amount = price.amount && price.currency ? `${money(price.amount, price.currency)} · ` : "";
  return { label: t("price.paid.unpaid"), detail: amount + t(`price.money.${price.money ?? "not_asked"}`),
    tone: "warning", icon: "clock" };
});
</script>

<template>
  <section
    :class="['card grid overflow-hidden', paid ? 'md:grid-cols-[1fr_1fr_1fr_2fr]' : 'md:grid-cols-[1fr_1fr_2fr]']"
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
    <div
      v-if="paid"
      :class="['p-4', TONES[paid.tone]]"
      data-testid="paid"
    >
      <h3 class="mb-1 text-sm">
        {{ t("price.paid.q") }}
      </h3>
      <CoverMark
        :cover="paid"
        detail
      />
    </div>
    <div class="p-4">
      <h3 class="mb-1 text-sm">
        {{ t("ticket.whyQ") }}
      </h3>
      <p class="text-md">
        {{ paid?.tone === "success" ? t("price.whyPaid") : why(ticket.cover, ticket.priority) }}
      </p>
    </div>
  </section>
</template>
