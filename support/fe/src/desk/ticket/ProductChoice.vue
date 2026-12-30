<script setup lang="ts">
// "Which product? One per ticket": the client's products with their cover, "I do not know yet", and, for a person who
// may change the client, another product we support. The site is asked only when the client has several.
import { computed, useId, watch } from "vue";

import { t } from "@/i18n";
import SelectField from "@/shared/SelectField.vue";

import CoverMark from "./CoverMark.vue";
import { shown, TONES, type TicketCover, type TicketForm } from "./ticket";

export interface Picked {
  /** A line's id, "unknown", "other", or "" while nothing is chosen. */
  choice: string;
  siteId: string;
  otherId: string;
}

const props = defineProps<{ form: TicketForm; mustKnow?: boolean }>();  // mustKnow: no "I do not know yet" (TKT-4)
const picked = defineModel<Picked>({ required: true });
const id = useId();

const several = computed(() => props.form.sites.length > 1);
const lines = computed(() => props.form.lines.filter((l) => !picked.value.siteId || l.site_id === picked.value.siteId));
const others = computed(() => props.form.products.filter(
  (p) => !picked.value.siteId || lines.value.every((l) => l.product_id !== p.id)));
const siteName = (siteId: string) => props.form.sites.find((s) => s.id === siteId)?.name ?? "";

const set = (change: Partial<Picked>) => (picked.value = { ...picked.value, ...change });

// A single product is filled in; with none, the product is not known. A choice that is no longer offered is dropped.
watch([() => props.form, () => picked.value.siteId], () => {
  const { choice, otherId } = picked.value;
  const offered = choice === "unknown" || lines.value.some((l) => l.id === choice)
    || (choice === "other" && props.form.may_add && others.value.length > 0);
  const only = lines.value.length === 1 ? lines.value[0]!.id
    : lines.value.length === 0 && !props.mustKnow ? "unknown" : "";
  const next = offered ? choice : only;
  const other = others.value.some((p) => p.id === otherId) ? otherId : "";
  if (next !== choice || other !== otherId) set({ choice: next, otherId: other });
}, { immediate: true });

const rows = computed(() => {
  const found: { value: string; name: string; note: string; cover?: TicketCover }[] = lines.value.map((l) => ({
    value: l.id, name: l.product_name, note: several.value ? siteName(l.site_id) : "", cover: l.cover }));
  if (!props.mustKnow)
    found.push({ value: "unknown", name: t("ticket.unknownProduct"), note: t("ticket.unknownProductNote") });
  if (props.form.may_add && others.value.length > 0) {
    const other = others.value.find((p) => p.id === picked.value.otherId);
    found.push({ value: "other", name: t("ticket.otherProduct"), note: t("ticket.otherProductNote"), cover: other?.cover });
  }
  return found;
});
</script>

<template>
  <div class="flex flex-col gap-3">
    <div v-if="several">
      <label
        :for="`${id}-site`"
        class="field-label"
      >{{ t("ticket.site") }}</label>
      <SelectField
        :id="`${id}-site`"
        :model-value="picked.siteId"
        :options="[{ value: '', label: t('ticket.siteAny') }, ...form.sites.map((s) => ({ value: s.id, label: s.name }))]"
        data-testid="ticket-site"
        @update:model-value="set({ siteId: $event ?? '' })"
      />
    </div>
    <fieldset
      class="flex min-w-0 flex-col gap-1.5"
      data-testid="ticket-products"
    >
      <legend class="field-label">
        {{ t("ticket.product") }}
      </legend>
      <label
        v-for="row in rows"
        :key="row.value"
        :class="['flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 has-focus-visible:outline-2 has-focus-visible:outline-accent',
                 picked.choice === row.value ? 'border-accent bg-accent-soft' : 'border-fv-line']"
      >
        <input
          type="radio"
          :name="id"
          :value="row.value"
          :checked="picked.choice === row.value"
          class="shrink-0 accent-accent"
          @change="set({ choice: row.value })"
        >
        <span class="min-w-0 grow">
          <bdi class="block text-md font-semibold text-ink-strong wrap-anywhere">{{ row.name }}</bdi>
          <bdi class="block text-xs text-text">{{ row.note }}</bdi>
        </span>
        <span
          v-if="row.cover"
          class="w-40 shrink-0 max-sm:w-32"
        ><CoverMark
          :cover="shown(row.cover)"
          detail
        /></span>
        <span
          v-else-if="row.value === 'unknown'"
          :class="['pill shrink-0', TONES.warning]"
        >{{ t("cover.toConfirm") }}</span>
      </label>
    </fieldset>
    <div v-if="picked.choice === 'other'">
      <label
        :for="`${id}-other`"
        class="field-label"
      >{{ t("ticket.otherLabel") }}</label>
      <SelectField
        :id="`${id}-other`"
        :model-value="picked.otherId"
        :options="[{ value: '', label: t('ticket.choose') }, ...others.map((p) => ({ value: p.id, label: p.name }))]"
        data-testid="ticket-other"
        @update:model-value="set({ otherId: $event ?? '' })"
      />
    </div>
  </div>
</template>
