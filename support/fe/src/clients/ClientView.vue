<script setup lang="ts">
// The page of one client, the same in both apps: sites (only with more than one), contacts and details.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientActions from "./ClientActions.vue";
import { longDate, type ClientPage } from "./client";

const route = useRoute();
const client = ref<ClientPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "error">("loading");
const severalSites = computed(() => (client.value?.sites.length ?? 0) > 1);
const details = computed(() => {
  const c = client.value;
  return c
    ? [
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

// The question on its way. Another client, "Try again" or leaving the page drops it.
let asked: AbortController | null = null;
onBeforeUnmount(() => {
  asked?.abort();
  asked = null;
});

async function load(id: string): Promise<void> {
  asked?.abort();
  const mine = (asked = new AbortController());
  state.value = "loading";
  client.value = null;
  const params = { path: { client_id: id } };
  let data: ClientPage | undefined;
  let status = 0;
  try {
    const answer = await api.GET("/api/clients/{client_id}", { params, signal: mine.signal });
    data = answer.data;
    status = answer.response.status;
  } catch {
    // No answer: shown as an error below.
  }
  if (asked !== mine) return;
  client.value = data ?? null;
  state.value = data ? "ready" : status === 404 ? "missing" : "error";
  // For "Opened last". Nothing on the page depends on it.
  if (data) api.POST("/api/clients/{client_id}/opened", { params }).catch(() => undefined);
}

/** A change was saved or read again. Answers may arrive out of order: an older one never replaces a newer one. */
function show(now: ClientPage): void {
  if (client.value?.id === now.id && now.version >= client.value.version) client.value = now;
}

watch(() => String(route.params.id ?? ""), (id) => id && void load(id), { immediate: true });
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
  <div
    v-else
    class="mx-auto max-w-6xl text-text"
    data-testid="client-page"
  >
    <nav
      v-if="route.name === 'contracts-client'"
      :aria-label="t('client.trail')"
      class="mb-3 truncate text-sm text-ink-muted"
    >
      <RouterLink
        :to="{ name: 'contracts-clients' }"
        class="font-semibold text-accent-text underline focus-visible:outline-2 focus-visible:outline-accent"
      >
        {{ t("clients.title") }}
      </RouterLink>
      <span aria-hidden="true"> › </span><bdi>{{ client.name }}</bdi>
    </nav>
    <ClientActions
      :client="client"
      @changed="show"
    />
    <h2 class="break-words text-xl font-bold text-ink-strong">
      <bdi>{{ client.name }}</bdi>
      <bdi
        v-if="client.name_ar"
        class="ml-2 text-base font-normal text-ink-muted"
      >{{ client.name_ar }}</bdi>
      <span
        v-if="client.archived_at"
        class="ml-2 rounded-full bg-bg-subtle px-2.5 py-1 align-middle text-xs font-semibold text-ink-muted"
      >{{ t("client.archived") }}</span>
    </h2>
    <p class="text-ink-muted">
      <template
        v-for="(part, i) in [client.city, client.phone].filter(Boolean)"
        :key="i"
      >
        <template v-if="i > 0">
          ·
        </template><bdi>{{ part }}</bdi>
      </template>{{ addedText }}
    </p>
    <p
      v-if="client.archived_at"
      class="mt-4 flex items-center gap-3 rounded-xl border border-border bg-surface p-4"
      data-testid="client-archived"
    >
      <AppIcon name="info" />{{ archivedText }}
    </p>

    <section
      v-if="severalSites"
      class="mt-5 rounded-xl border border-border bg-surface p-4"
      aria-labelledby="client-sites"
    >
      <h3
        id="client-sites"
        class="mb-2 font-bold text-ink-strong"
      >
        {{ t("client.sites") }}
      </h3>
      <ul>
        <li
          v-for="site in client.sites"
          :key="site.id"
          class="grid gap-x-4 gap-y-1 border-t border-border py-3 md:grid-cols-3"
        >
          <span class="min-w-0 break-words">
            <bdi class="block font-semibold text-ink-strong">{{ site.name }}</bdi>
            <span class="block text-sm text-ink-muted">{{ [site.city, site.address].filter(Boolean).join(" · ") }}</span>
          </span>
          <span><span class="text-sm text-ink-muted">{{ t("client.timeZone") }}:</span> {{ site.time_zone }}</span>
          <span
            v-if="site.note"
            class="min-w-0 whitespace-pre-line break-words"
          ><span class="text-sm text-ink-muted">{{ t("client.note") }}:</span> {{ site.note }}</span>
        </li>
      </ul>
    </section>

    <section
      class="mt-5 rounded-xl border border-border bg-surface p-4"
      aria-labelledby="client-contacts"
    >
      <h3
        id="client-contacts"
        class="mb-2 font-bold text-ink-strong"
      >
        {{ t("client.contacts") }}
      </h3>
      <p
        v-if="client.contacts.length === 0"
        class="text-ink-muted"
      >
        {{ t("client.noContacts") }}
      </p>
      <ul v-else>
        <li
          v-for="contact in client.contacts"
          :key="contact.id"
          :class="['grid gap-x-4 gap-y-1 border-t border-border py-3', severalSites ? 'md:grid-cols-4' : 'md:grid-cols-3']"
        >
          <span class="min-w-0 break-words">
            <bdi class="font-semibold text-ink-strong">{{ contact.name }}</bdi>
            <span
              v-if="contact.is_main"
              class="ml-2 whitespace-nowrap rounded-full bg-fv-area-teal-bg px-2 py-0.5 text-xs font-semibold text-fv-area-teal-ink"
            >{{ t("client.mainContact") }}</span>
            <span
              v-if="contact.job_title"
              class="block text-sm text-ink-muted"
            >{{ contact.job_title }}</span>
          </span>
          <span><span class="text-sm text-ink-muted">{{ t("client.phone") }}:</span> <bdi>{{ contact.phone ?? t("client.none") }}</bdi></span>
          <span class="min-w-0 break-words"><span class="text-sm text-ink-muted">{{ t("client.email") }}:</span> {{ contact.email ?? t("client.none") }}</span>
          <span
            v-if="severalSites"
            class="min-w-0 break-words"
          ><span class="text-sm text-ink-muted">{{ t("client.site") }}:</span> <bdi>{{ contact.site ?? t("client.allSites") }}</bdi></span>
        </li>
      </ul>
    </section>

    <section
      class="mt-5 rounded-xl border border-border bg-surface p-4"
      aria-labelledby="client-details"
    >
      <h3
        id="client-details"
        class="mb-2 font-bold text-ink-strong"
      >
        {{ t("client.details") }}
      </h3>
      <dl class="grid gap-4 md:grid-cols-2">
        <div
          v-for="item in details"
          :key="item.label"
          class="min-w-0"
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
