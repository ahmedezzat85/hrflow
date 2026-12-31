<script setup lang="ts">
// The right-hand "Details" panel. A missing detail is marked "to confirm"; work may start all the same.
import { computed } from "vue";

import { RouterLink } from "vue-router";

import { t, type TextKey } from "@/i18n";

import { moment, TONES, type TicketPage } from "./ticket";

const props = defineProps<{ ticket: TicketPage }>();

/** `text` null: the detail is missing. */
const rows = computed(() => {
  const ticket = props.ticket;
  const bought = ticket.distributor_name ?? (ticket.bought === "direct" ? t("ticket.direct") : null);
  const who = ticket.contact;
  const contact = who && [who.distributor_name
    ? t("ticket.distributorPerson", { name: who.name, distributor: who.distributor_name })
    : who.name, who.phone].filter(Boolean).join("\n");
  return [
    { label: t("ticket.site"), text: ticket.site?.name ?? null },
    { label: t("ticket.productLabel"), text: ticket.product_name },
    ...(ticket.product_name ? [{ label: t("ticket.boughtLabel"), text: bought }] : []),
    { label: t("ticket.contact"), text: contact },
    { label: t("ticket.openedAt"), text: moment(ticket.created_at) },
    { label: t("ticket.cameBy"), text: t("ticket.cameFirst",
      { came: t(`ticket.came.${ticket.came_by}` as TextKey), at: moment(ticket.first_contact_at) }) },
  ];
});
</script>

<template>
  <aside class="card p-4">
    <h3 class="card-title mb-3">
      {{ t("ticket.details") }}
    </h3>
    <dl
      class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-md"
      data-testid="ticket-details"
    >
      <template
        v-for="row in rows"
        :key="row.label"
      >
        <dt class="text-sm text-ink-muted">
          {{ row.label }}
        </dt>
        <dd class="font-semibold whitespace-pre-line text-ink-strong wrap-anywhere">
          <bdi v-if="row.text">{{ row.text }}</bdi>
          <span
            v-else
            :class="['pill', TONES.warning]"
          >{{ t("cover.toConfirm") }}</span>
        </dd>
      </template>
      <template v-if="ticket.around.fault">
        <dt class="text-sm text-ink-muted">
          {{ t("faults.fault") }}
        </dt>
        <dd>
          <RouterLink
            class="link font-semibold"
            :to="{ name: 'desk-fault', params: { id: ticket.around.fault.id } }"
          >
            {{ t(ticket.around.fault.tickets === 1 ? "faults.linkOne" : "faults.link",
                 { number: ticket.around.fault.number, count: String(ticket.around.fault.tickets) }) }}
          </RouterLink>
        </dd>
      </template>
    </dl>
  </aside>
</template>
