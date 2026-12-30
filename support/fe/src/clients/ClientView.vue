<script setup lang="ts">
// The page of one client, the same in both apps: products, sites (only with more than one), contacts and details.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { sameDecision, useGrace, type Given } from "@/contracts/grace";
import GraceDialog from "@/contracts/GraceDialog.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import ClientTickets from "@/desk/ClientTickets.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientActions from "./ClientActions.vue";
import { longDate } from "./client";
import ClientContacts from "./ClientContacts.vue";
import ClientContracts from "./ClientContracts.vue";
import ClientProducts from "./ClientProducts.vue";
import ClientReleases, { type ReleaseButton } from "./ClientReleases.vue";
import ClientSites from "./ClientSites.vue";
import type { CoverFilter } from "./cover";
import CoverSummary from "./CoverSummary.vue";
import { justMoved } from "./moving";
import { useClientPage } from "./page";
import { dateText } from "./products";
import SaidNotes from "./SaidNotes.vue";
import { useCover } from "./useCover";

const route = useRoute();
const session = useSession();
// Tickets are Support's to show: contract permissions alone see no box.
const maySeeTickets = computed(() => session.person?.permissions.has("desk.ticket.read") ?? false);
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayChangeNow = computed(() => mayChange.value && !client.value?.archived_at); // an archived client is restored first
const sites = ref<InstanceType<typeof ClientSites> | null>(null);
const contacts = ref<InstanceType<typeof ClientContacts> | null>(null);
const { client, state, said, outdated, load, show, readAgain } = useClientPage(() => String(route.params.id ?? ""));
// "Moved: ..." stays on the right client's page until that page is left (CON-12).
watch(() => String(route.params.id ?? ""), (now) => {
  if (justMoved.value && justMoved.value.to !== now) justMoved.value = null;
});
onBeforeUnmount(() => (justMoved.value = null));
const movedText = computed(() => {
  const c = client.value;
  if (!c?.moved_to || !c.archived_at) return "";
  const date = longDate(c.archived_at);
  return c.archived_by ? t("move.movedOn", { name: c.archived_by, date }) : t("move.movedOnOnly", { date });
});
const details = computed(() => {
  const c = client.value;
  return c
    ? [
        // On a phone the line under the name does not have it (PhoneCover).
        { label: t("client.phone"), value: c.phone, class: "md:hidden" },
        { label: t("client.legalName"), value: c.legal_name },
        { label: t("client.taxNumber"), value: c.tax_number },
        { label: t("client.address"), value: c.address },
        { label: t("client.staffNote"), value: c.note },
      ]
    : [];
});
const archivedText = computed(() => {
  const c = client.value;
  if (!c?.archived_at) return "";
  const date = longDate(c.archived_at);
  return c.archived_by ? t("client.archivedBy", { name: c.archived_by, date }) : t("client.archivedOn", { date });
});

// A new client has no city or phone yet.
const addedText = computed(() => {
  const c = client.value;
  if (!c || c.city || c.phone) return "";
  const date = longDate(c.added_at);
  return c.added_by ? t("client.addedBy", { name: c.added_by, date }) : t("client.addedOn", { date });
});

const filter = ref<CoverFilter>("all");
const { cover, lines: coverLines, state: coverState, read: readCover } = useCover(client, readAgain, () => {
  filter.value = "all"; // a changed line is never left hidden behind a tab
});
// Cover is given and ended in the Contracts app only, and never for an archived client.
const mayActOnCover = computed(() => route.name === "contracts-client" && !client.value?.archived_at);
// Grace (CON-5a): a manager, in the Contracts app. Read again with the cover.
const grace = useGrace(() => (mayActOnCover.value && cover.value && client.value
  ? { client: client.value.id, stamp: JSON.stringify(cover.value.of) } : null));
const graceByLine = computed(() => {
  const all = grace.found.value?.covers ?? [];
  return new Map(all.filter((one) => !one.given).map((one) => [one.line_id, sameDecision(one, all)]));
});
const graceForm = ref<InstanceType<typeof GraceDialog> | null>(null);
function graceGiven(given: Given[]): void {
  said.value = { title: t("grace.done"), text: given.length ? given.map(({ cover, until }) => t("grace.doneClient",
    { what: `${cover.site_name} · ${cover.product_name}`, date: dateText(until) })).join(" ") : t("grace.doneUnsaid") };
}
// The free first year is staff's own step, not a manager's (CON-11).
const mayStartFree = computed(() => mayActOnCover.value
  && (session.person?.permissions.has("contracts.agreement.write") ?? false));
// Early release (CON-5a): the contracts that have a line waiting for it, by the numbers the lines say.
const waiting = computed(() => {
  const numbers = new Set(cover.value?.lines.filter((line) => line.reason_code === "waits_release")
    .map((line) => line.agreement_number));
  return (cover.value?.contracts ?? []).filter((one) => numbers.has(one.number));
});
const releaseButtons = ref<ReadonlyMap<string, ReleaseButton>>(new Map());
watch(mayActOnCover, () => (releaseButtons.value = new Map()));
const toConfirm = computed(() => cover.value?.lines.some((line) => line.result === "to_confirm") ?? false);
const mainContact = computed(() => client.value?.contacts.find((c) => c.is_main)?.name);
// The label stays outside the name, so that an Arabic name keeps its own direction.
const headLine = computed(() => [
  { label: "", value: client.value?.city },
  { label: t("cover.contact"), value: mainContact.value },
  { label: "", value: client.value?.phone },
].filter((part): part is { label: string; value: string } => !!part.value));
</script>

<template>
  <LoadingState v-if="state === 'loading'" />
  <EmptyState
    v-else-if="state === 'missing'"
    :title="t('client.notFoundTitle')"
    :text="t('client.notFoundText')"
  />
  <ErrorState
    v-else-if="state === 'error' || !client"
    @retry="load(String(route.params.id))"
  />
  <!-- A duplicate that was moved (CON-12): only where its records are now. -->
  <div
    v-else-if="client.moved_to"
    class="text-text"
    data-testid="client-moved"
  >
    <h2 class="break-words text-xl">
      <bdi>{{ client.name }}</bdi>
      <span class="ml-2 rounded-full bg-bg-subtle px-2.5 py-1 align-middle text-xs font-semibold text-ink-muted">{{
        t("client.archived") }}</span>
    </h2>
    <p class="text-ink-muted">
      {{ movedText }}
    </p>
    <div class="mt-4 flex flex-wrap items-center gap-3 card p-4">
      <AppIcon name="info" />
      <div class="min-w-0 grow">
        <p class="break-words font-semibold text-ink-strong">
          {{ t("move.movedTo", { name: client.moved_to.name }) }}
        </p>
        <p>{{ t("move.movedToText") }}</p>
      </div>
      <RouterLink
        :to="{ name: route.name ?? undefined, params: { id: client.moved_to.id } }"
        class="btn btn-fill"
      >
        {{ t("move.openRight", { name: client.moved_to.name }) }}
      </RouterLink>
    </div>
  </div>
  <div
    v-else
    class="text-text"
    data-testid="client-page"
  >
    <nav
      v-if="route.name === 'contracts-client'"
      :aria-label="t('client.trail')"
      class="mb-3 truncate text-sm text-ink-muted"
    >
      <RouterLink
        :to="{ name: 'contracts-clients' }"
        class="link"
      >
        {{ t("clients.title") }}
      </RouterLink>
      <span aria-hidden="true"> › </span><bdi>{{ client.name }}</bdi>
    </nav>
    <ClientActions
      :client="client"
      @changed="said = null; show($event)"
      @add-site="sites?.add()"
    />
    <h2 class="break-words text-xl">
      <bdi>{{ client.name }}</bdi>
      <bdi
        v-if="client.name_ar"
        class="ml-2 inline-block text-base font-normal text-ink-muted"
      >{{ client.name_ar }}</bdi>
      <span
        v-if="client.archived_at"
        class="ml-2 rounded-full bg-bg-subtle px-2.5 py-1 align-middle text-xs font-semibold text-ink-muted"
      >{{ t("client.archived") }}</span>
    </h2>
    <p class="text-ink-muted max-md:hidden">
      <template
        v-for="(part, i) in headLine"
        :key="i"
      >
        <template v-if="i > 0">
          ·
        </template>
        <template v-if="part.label">
          {{ `${part.label} ` }}
        </template>
        <bdi>{{ part.value }}</bdi>
      </template>
      {{ addedText }}
    </p>
    <!-- On a phone: the city and the day the cover is of (PhoneCover). -->
    <p class="text-ink-muted md:hidden">
      <bdi v-if="client.city">{{ client.city }}</bdi>
      <template v-if="client.city && cover?.day">
        ·
      </template>
      <template v-if="cover?.day">
        {{ t("cover.onShort", { date: dateText(cover.day) }) }}
      </template>
      <template v-if="cover?.day && addedText">
        ·
      </template>
      {{ addedText }}
    </p>
    <p
      v-if="client.archived_at"
      class="mt-4 flex items-center gap-3 card p-4"
      data-testid="client-archived"
    >
      <AppIcon name="info" />{{ archivedText }}
    </p>

    <p
      v-if="justMoved?.to === client.id"
      role="status"
      class="clear-both mt-4 flex items-start gap-3 rounded-lg border border-success bg-surface p-4"
      data-testid="moved-here"
    >
      <AppIcon
        name="check"
        class="mt-1 text-success"
      /><span class="min-w-0 break-words">{{ justMoved.text }}</span>
    </p>

    <SaidNotes
      :said="said"
      :may-undo="mayChangeNow"
      :outdated="outdated"
      @undo="contacts?.makeMain($event)"
      @retry="readAgain(client.id)"
    />

    <div
      v-if="coverState === 'error'"
      role="alert"
      class="mt-4 flex flex-wrap items-center gap-3 card p-4"
    >
      {{ t("cover.failed") }}
      <button
        type="button"
        class="link"
        @click="readCover()"
      >
        {{ t("states.retry") }}
      </button>
    </div>
    <div
      v-if="toConfirm && route.name === 'contracts-client' && !client.archived_at"
      class="clear-both mt-4 flex items-start gap-3 rounded-xl bg-warning-soft p-4"
      data-testid="client-to-confirm"
    >
      <span class="mt-0.5 text-warning"><AppIcon name="clock" /></span>
      <div class="min-w-0">
        <p class="font-semibold text-warning">
          {{ t("direct.banner") }}
        </p>
        <p class="text-sm">
          {{ t("direct.bannerText") }}
        </p>
      </div>
    </div>
    <CoverSummary
      v-if="cover"
      v-model="filter"
      :client="client"
      :cover="cover"
      :billed="route.name === 'contracts-client'"
    />

    <ClientReleases
      v-if="mayActOnCover"
      :key="client.id"
      class="mb-4"
      :waiting="waiting"
      @buttons="releaseButtons = $event"
      @covered="readCover()"
    />
    <ClientProducts
      :client="client"
      :may-change="mayChangeNow"
      :cover="coverLines"
      :reading="coverState === 'loading'"
      :filter="filter"
      :manage="mayActOnCover ? cover?.manage ?? null : null"
      :grace="graceByLine"
      :may-start-free="mayStartFree"
      :release="releaseButtons"
      @grace="graceForm?.open($event)"
      @changed="show"
      @said="said = $event"
      @covered="readCover()"
      @stale="readAgain(client.id); readCover()"
    />
    <div
      v-if="grace.failed.value"
      class="mt-3 flex flex-wrap items-center gap-2 text-sm text-ink-muted"
    >
      <p>{{ t("grace.unread") }}</p>
      <button
        type="button"
        class="btn btn-link"
        @click="grace.read()"
      >
        {{ t("states.retry") }}
      </button>
    </div>
    <GraceDialog
      ref="graceForm"
      :client-name="client.name"
      :longest-days="grace.found.value?.longest_days ?? 0"
      @tried="readCover()"
      @given="graceGiven"
    />
    <ClientTickets
      v-if="maySeeTickets"
      :client-id="client.id"
    />
    <ClientContracts
      v-if="cover"
      :contracts="cover.contracts"
      :linked="route.name === 'contracts-client'"
    />
    <ClientSites
      ref="sites"
      :client="client"
      :may-change="mayChangeNow"
      @changed="show"
      @said="said = $event"
    />
    <ClientContacts
      ref="contacts"
      :client="client"
      :may-change="mayChangeNow"
      @changed="show"
      @said="said = $event"
    />

    <section
      class="mt-5 card p-4"
      aria-labelledby="client-details"
    >
      <h3
        id="client-details"
        class="card-title mb-2"
      >
        {{ t("client.details") }}
      </h3>
      <dl class="grid gap-4 md:grid-cols-2">
        <div
          v-for="item in details"
          :key="item.label"
          :class="['min-w-0', item.class]"
        >
          <dt class="text-sm text-ink-muted">
            {{ item.label }}
          </dt>
          <dd :class="['whitespace-pre-line break-words font-semibold', item.value ? 'text-ink-strong' : 'text-ink-muted']">
            <bdi>{{ item.value ?? t("client.notSet") }}</bdi>
          </dd>
        </div>
      </dl>
    </section>
  </div>
</template>
