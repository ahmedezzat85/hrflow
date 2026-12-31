<script setup lang="ts">
// The two deadlines of a ticket (SLA-1): first reply and solution, each with what is left and a bar of the time used.
// The backend works them out; they are as of when the page was read.
import { computed } from "vue";

import { t } from "@/i18n";

import { moment, span } from "../deadline";
import type { TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage }>();

const TONES = {
  success: { text: "text-success", bar: "bg-success" },
  danger: { text: "text-danger", bar: "bg-danger" },
  warning: { text: "text-warning", bar: "bg-warning" },
  info: { text: "text-info", bar: "bg-info" },
  none: { text: "text-ink-muted", bar: "bg-fv-line" },
} as const;

const cards = computed(() => {
  const found = props.ticket.clocks;
  if (!found) return [];
  const rule = t(found.around_the_clock ? "deadline.always" : "deadline.supportHours");
  return (["first_reply", "solution"] as const).map((name) => {
    const clock = found[name];
    const due = clock.due_at ? moment(clock.due_at) : "";
    const done = clock.done_at ? moment(clock.done_at) : "";
    const replied = name === "first_reply" && found.first_reply.replied;
    let tone: keyof typeof TONES = "none";
    let state = t("deadline.notStarted");
    let note = t("deadline.noWork");
    if (clock.state === "met" || clock.state === "missed") {
      tone = clock.state === "met" ? "success" : "danger";
      state = t(`deadline.${clock.state}`);
      note = `${t(replied ? "deadline.repliedAt" : "deadline.finishedAt", { at: done, due })} · ${rule}`;
    } else if (clock.state === "running") {
      tone = clock.near ? "warning" : "info";
      state = t("deadline.left", { time: span(clock.minutes) });
      note = `${t("deadline.dueAt", { due })} · ${rule}`;
    } else if (clock.state === "overdue") {
      tone = "danger";
      state = t("deadline.late", { time: span(clock.minutes) });
      note = `${t("deadline.wasDueAt", { due })} · ${rule}`;
    } else if (clock.state === "paused") {
      const reason = props.ticket.around.wait_reason;
      state = t("deadline.paused");
      note = `${reason ? t(`ticketLife.waits.${reason}` as "ticketLife.waits.client_reply") + " · " : ""}${t("deadline.left", { time: span(clock.minutes) })}`;
    }
    return { name, tone: TONES[tone], state, note, percent: clock.percent };
  });
});
</script>

<template>
  <div
    v-if="cards.length"
    class="mt-3 grid gap-3 md:grid-cols-2"
    data-testid="ticket-clocks"
  >
    <section
      v-for="card in cards"
      :key="card.name"
      class="card px-4 py-3"
      :data-clock="card.name"
    >
      <h2 class="font-semibold text-ink-strong">
        {{ t(`deadline.clocks.${card.name}`) }} — <span :class="card.tone.text">{{ card.state }}</span>
      </h2>
      <div
        class="mt-2 h-2 overflow-hidden rounded-full bg-fv-canvas"
        role="progressbar"
        :aria-label="t('deadline.used', { clock: t(`deadline.clocks.${card.name}`) })"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="card.percent"
      >
        <div
          :class="['h-full rounded-full', card.tone.bar]"
          :style="{ width: `${card.percent}%` }"
        />
      </div>
      <p class="mt-2 text-sm text-ink-muted">
        {{ card.note }}
      </p>
    </section>
  </div>
</template>
