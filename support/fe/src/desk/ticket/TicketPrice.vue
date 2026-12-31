<script setup lang="ts">
// The price of a ticket no contract covers (PAY-1): the next thing to do, the prices sent with their answers, and the
// paid time left. Nothing here stops a session.
import { computed, onBeforeUnmount, ref } from "vue";

import { t, type TextKey } from "@/i18n";

import { money, standing, type Offer, type Offers } from "./offers";
import PriceAnswerDialog from "./PriceAnswerDialog.vue";
import PriceDialog from "./PriceDialog.vue";
import { spent } from "./sessions";
import { moment, TONES, type TicketPage } from "./ticket";

const NEARLY_USED_SECONDS = 30 * 60;

const props = defineProps<{ ticket: TicketPage; offers: Offers }>();
const emit = defineEmits<{ saved: [] }>();

const price = ref<InstanceType<typeof PriceDialog> | null>(null);
const answer = ref<InstanceType<typeof PriceAnswerDialog> | null>(null);

const main = computed(() => standing(props.offers));
const waiting = computed(() => props.offers.offers.filter((o) => o.state === "sent"));

const now = ref(Date.now());
const tick = setInterval(() => (now.value = Date.now()), 30_000);
onBeforeUnmount(() => clearInterval(tick));
const used = computed(() => {
  const time = props.offers.paid_time;
  if (!time) return 0;
  const to = Math.max(now.value, new Date(time.now).getTime());
  return time.ended_seconds
    + time.running_since.reduce((sum, since) => sum + (to - new Date(since).getTime()) / 1000, 0);
});
const nearlyUsed = computed(() => {
  const bought = props.offers.paid_time?.bought_hours ?? 0;
  return bought > 0 && bought * 3600 - used.value <= NEARLY_USED_SECONDS;
});

const next = computed(() => {
  const found = main.value;
  // Work that started or may start before its money has its own banner.
  if (found?.early || props.offers.held) return null;
  if (found?.state === "sent") return { tone: "info", title: "price.next.answer", text: "price.next.answerText" };
  if (found?.state === "accepted" && !found.started && props.offers.may_price) {
    // Finance refused the request or voided the invoice.
    return { tone: "warning", title: "price.next.again", text: "price.next.againText" };
  }
  if (found?.state === "accepted" && !found.started) {
    return { tone: "warning", title: "price.next.payment", text: "price.next.paymentText" };
  }
  if (found?.started && ["new", "open", "waiting"].includes(props.ticket.status)) {
    return { tone: "success", title: "price.next.paid", text: "price.next.paidText" };
  }
  if (props.offers.may_price) return { tone: "warning", title: "price.next.set", text: "price.next.setText" };
  return null;
});

const what = (o: Offer): string => [
  o.extra ? t("price.moreHours") : t(`price.kinds.${o.kind}` as TextKey),
  o.hours ? t("price.hoursCount", { hours: String(o.hours) }) : "",
  o.amount && o.currency ? money(o.amount, o.currency) : "",
].filter(Boolean).join(" · ");

function state(o: Offer): string {
  if (o.state === "accepted") return t(`price.money.${o.money ?? "not_asked"}` as TextKey);
  return t(`price.states.${o.state}` as TextKey);
}
const who = (o: Offer): string => (o.answered_name && o.answered_how
  ? t(o.state === "declined" ? "price.declinedBy" : "price.acceptedBy",
      { name: o.answered_name, how: t(`price.by.${o.answered_how}` as TextKey) })
  : "");
</script>

<template>
  <div class="flex flex-col gap-3">
    <div
      v-if="next"
      :class="['flex flex-wrap items-center gap-3 rounded-lg p-3 text-md', TONES[next.tone as keyof typeof TONES]]"
      data-testid="price-next"
    >
      <p class="grow">
        <span class="font-semibold">{{ t(next.title as TextKey) }}</span>
        {{ t(next.text as TextKey) }}
      </p>
      <button
        v-if="offers.may_price"
        type="button"
        :class="['btn', main ? 'btn-outline' : 'btn-fill']"
        @click="price?.open(false)"
      >
        {{ t("price.set") }}
      </button>
    </div>

    <p
      v-if="nearlyUsed"
      :class="['rounded-lg p-3 text-md', TONES.warning]"
      data-testid="paid-time-warning"
    >
      <span class="font-semibold">{{ t("price.nearlyUsed") }}</span>
      {{ t("price.nearlyUsedText") }}
    </p>

    <section
      v-if="offers.offers.length"
      class="card flex flex-col gap-3 p-4"
      data-testid="ticket-price"
    >
      <div class="flex flex-wrap items-center gap-3">
        <h3 class="card-title grow">
          {{ t("price.title") }}
        </h3>
        <button
          v-if="offers.may_ask_hours"
          type="button"
          class="btn btn-outline"
          @click="price?.open(true)"
        >
          {{ t("price.askHours") }}
        </button>
      </div>
      <p
        v-if="offers.paid_time"
        class="text-md"
        data-testid="paid-time"
      >
        {{ t("price.used", { used: spent(used), bought: String(offers.paid_time.bought_hours) }) }}
      </p>
      <ul class="flex flex-col gap-3">
        <li
          v-for="o in offers.offers"
          :key="o.id"
          class="flex flex-wrap items-center gap-x-3 gap-y-1 text-md"
        >
          <div class="min-w-0 grow">
            <p class="text-ink-strong">
              <bdi>{{ what(o) }}</bdi>
            </p>
            <p class="text-xs text-ink-muted">
              {{ [state(o), who(o), moment(o.sent_at)].filter(Boolean).join(" · ") }}
            </p>
            <a
              v-if="o.agreement_id"
              class="link text-sm"
              :href="`/contracts/contracts/${o.agreement_id}`"
            >{{ t("ticket.openContract", { number: o.agreement_number ?? "" }) }}</a>
          </div>
          <button
            v-if="offers.may_answer && waiting.includes(o)"
            type="button"
            class="btn btn-fill"
            @click="answer?.open(o)"
          >
            {{ t("price.answer") }}
          </button>
        </li>
      </ul>
    </section>

    <PriceDialog
      ref="price"
      :ticket="ticket"
      :offers="offers"
      @saved="emit('saved')"
    />
    <PriceAnswerDialog
      ref="answer"
      :ticket="ticket"
      @saved="emit('saved')"
    />
  </div>
</template>
