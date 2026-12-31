<script setup lang="ts">
// Work before its money (PAY-2): the banner that says why work may or may not go on, what is owed, and the decisions.
import { computed, ref } from "vue";

import { t, type TextKey } from "@/i18n";

import type { MoneyAsk } from "../decisions/money";
import MoneyDialog from "../decisions/MoneyDialog.vue";
import ChargeDialog from "./ChargeDialog.vue";
import { answered, money, type Charge, type Offer, type Offers } from "./offers";
import { moment, TONES, type TicketPage } from "./ticket";
import { api } from "@/api/client";

const props = defineProps<{ ticket: TicketPage; offers: Offers }>();
const emit = defineEmits<{ saved: [] }>();

const dialog = ref<InstanceType<typeof MoneyDialog> | null>(null);
const charge = ref<InstanceType<typeof ChargeDialog> | null>(null);
const problem = ref("");

const live = computed(() => ["new", "open", "waiting"].includes(props.ticket.status));
const offerOf = (c: Charge) => props.offers.offers.find((o) => o.id === c.offer_id);
const ask = (more: Omit<MoneyAsk, "ticketId" | "number">) =>
  dialog.value?.open({ ticketId: props.ticket.id, number: props.ticket.number, ...more });

const reversed = computed(() => props.offers.charges.filter((c) => c.unpaid && c.reversed_at));
const asked = computed(() => props.offers.offers.find((o) => o.release_request));
const early = computed(() => props.offers.offers.find((o) => o.state === "accepted" && o.current && o.early));
const unpriced = computed(() => props.offers.charges.find((c) => c.unpaid && !c.offer_id));
/** An accepted price whose work still waits for the money: it can be released, or a release asked for. */
const stopped = computed(() => (live.value ? props.offers.offers.find((o) => o.state === "accepted" && o.current
  && !o.started && !o.early && !o.release_request && o.money !== "paid"
  && !props.offers.charges.some((c) => c.offer_id === o.id)) : undefined));

const reverse = (c: Charge) => ask({ mode: "reversal", chargeId: c.id, amount: c.amount, currency: c.currency,
  worked: props.offers.worked_seconds });
const decide = (o: Offer) => ask({ mode: "decide", offerId: o.id, requestId: o.release_request!.id,
  by: o.release_request!.by, why: o.release_request!.reason, amount: o.amount, currency: o.currency,
  owes: o.release_request!.owes, trusted: o.release_request!.trusted });
const release = (o: Offer) => ask({ mode: props.offers.may_release ? "release" : "ask", offerId: o.id });

const what = (c: Charge) => t(`money.why.${c.reversed_at ? "reversed" : c.basis}` as TextKey);
function state(c: Charge): string {
  if (c.waived_at) return t("money.waivedBy", { name: c.waived_by ?? t("ticketLife.someone"), at: moment(c.waived_at) });
  if (!c.offer_id) return t("money.toBePriced");
  if (!c.unpaid) return t("price.money.paid");
  return t(`price.money.${c.money ?? "not_asked"}` as TextKey);
}
// Nothing to waive yet while a job to be priced is still being worked on.
const mayWaive = (c: Charge) => props.offers.may_waive && c.unpaid && c.money !== "part_paid"
  && (!!c.offer_id || props.ticket.status === "closed");

async function invoice(c: Charge): Promise<void> {
  problem.value = "";
  const answer = await answered(api.POST("/api/desk/tickets/{ticket_id}/charges/{charge_id}/invoice",
    { params: { path: { ticket_id: props.ticket.id, charge_id: c.id } } }));
  if ("problem" in answer) return void (problem.value = t(answer.problem));
  emit("saved");
}
const BANNER = "flex flex-wrap items-center gap-3 rounded-lg p-3 text-md";
</script>

<template>
  <div class="flex flex-col gap-3 empty:hidden">
    <div
      v-for="c in reversed"
      :key="c.id"
      :class="[BANNER, c.choice === 'continue' ? TONES.warning : TONES.danger]"
      data-testid="money-reversed"
    >
      <p class="grow">
        <span class="font-semibold">{{ t(`money.banner.reversed.${c.choice ?? "open"}` as TextKey) }}</span>
        {{ t(`money.banner.reversedText.${c.choice ?? "open"}` as TextKey) }}
      </p>
      <button
        v-if="offers.may_release && live"
        type="button"
        class="btn btn-outline"
        @click="reverse(c)"
      >
        {{ t("money.decideButton") }}
      </button>
    </div>
    <div
      v-if="asked?.release_request"
      :class="[BANNER, TONES.info]"
      data-testid="money-asked"
    >
      <p class="grow">
        <span class="font-semibold">{{ t("money.banner.waiting") }}</span>
        {{ t("money.banner.asked", { name: asked.release_request.by ?? t("ticketLife.someone"),
                                     at: moment(asked.release_request.at) }) }}
      </p>
      <button
        v-if="offers.may_release"
        type="button"
        class="btn btn-fill"
        @click="decide(asked)"
      >
        {{ t("money.decideButton") }}
      </button>
    </div>
    <div
      v-if="early && !reversed.length"
      :class="[BANNER, early.early === 'release' ? TONES.success : TONES.info]"
      data-testid="money-early"
    >
      <p class="grow">
        <span class="font-semibold">{{ t(`money.banner.${early.early!}`) }}</span>
        {{ early.early === "trusted" && early.trusted_used && early.trusted_limit && early.currency
          ? t("money.banner.inUse", { used: money(early.trusted_used, early.currency),
                                      limit: money(early.trusted_limit, early.currency) })
          : t("money.banner.tracked") }}
      </p>
    </div>
    <div
      v-if="stopped && (offers.may_release || offers.may_ask_release)"
      :class="[BANNER, TONES.warning]"
      data-testid="money-stopped"
    >
      <p class="grow">
        {{ t("money.banner.stopped") }}
      </p>
      <button
        type="button"
        class="btn btn-outline"
        @click="release(stopped)"
      >
        {{ t(offers.may_release ? "money.release.title" : "money.ask.title") }}
      </button>
    </div>
    <div
      v-if="unpriced"
      :class="[BANNER, TONES.warning]"
      data-testid="money-critical"
    >
      <p class="grow">
        <span class="font-semibold">{{ t("money.banner.critical") }}</span>
        {{ t("money.banner.criticalText") }}
      </p>
      <button
        v-if="offers.may_charge"
        type="button"
        class="btn btn-fill"
        @click="charge?.open()"
      >
        {{ t("money.charge.title") }}
      </button>
    </div>

    <section
      v-if="offers.charges.length"
      class="card flex flex-col gap-3 p-4"
      data-testid="ticket-owed"
    >
      <h3 class="card-title">
        {{ t("money.owed") }}
      </h3>
      <p
        v-if="problem"
        class="text-md text-danger"
        role="alert"
      >
        {{ problem }}
      </p>
      <ul class="flex flex-col gap-3">
        <li
          v-for="c in offers.charges"
          :key="c.id"
          class="flex flex-wrap items-center gap-x-3 gap-y-1 text-md"
        >
          <div class="min-w-0 grow">
            <p class="text-ink-strong">
              <bdi>{{ [what(c), c.amount && c.currency ? money(c.amount, c.currency) : ""].filter(Boolean).join(" · ") }}</bdi>
            </p>
            <p class="text-xs text-ink-muted wrap-anywhere">
              <bdi>{{ [state(c), c.waived_reason, offerOf(c)?.billed_to].filter(Boolean).join(" · ") }}</bdi>
            </p>
          </div>
          <button
            v-if="c.may_ask_invoice"
            type="button"
            class="btn btn-outline"
            @click="invoice(c)"
          >
            {{ t("money.askFinance") }}
          </button>
          <button
            v-if="mayWaive(c)"
            type="button"
            class="btn btn-outline"
            @click="ask({ mode: 'waive', chargeId: c.id, amount: c.amount, currency: c.currency })"
          >
            {{ t("money.waive.button") }}
          </button>
        </li>
      </ul>
    </section>

    <MoneyDialog
      ref="dialog"
      @saved="emit('saved')"
    />
    <ChargeDialog
      ref="charge"
      :ticket="ticket"
      :offers="offers"
      @saved="emit('saved')"
    />
  </div>
</template>
