<script setup lang="ts">
// The page of one client, the same in both apps: products, sites (only with more than one), contacts and details.
import { computed, ref } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientActions from "./ClientActions.vue";
import { longDate } from "./client";
import ClientContacts from "./ClientContacts.vue";
import ClientProducts from "./ClientProducts.vue";
import ClientSites from "./ClientSites.vue";
import { useClientPage } from "./page";
import SaidNotes from "./SaidNotes.vue";

const route = useRoute();
const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayChangeNow = computed(() => mayChange.value && !client.value?.archived_at); // an archived client is restored first
const sites = ref<InstanceType<typeof ClientSites> | null>(null);
const contacts = ref<InstanceType<typeof ClientContacts> | null>(null);
const { client, state, said, outdated, load, show, readAgain } = useClientPage(() => String(route.params.id ?? ""));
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
      v-if="mayChange"
      :client="client"
      @changed="said = null; show($event)"
      @add-site="sites?.add()"
    />
    <h2 class="break-words text-xl">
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
      class="mt-4 flex items-center gap-3 card p-4"
      data-testid="client-archived"
    >
      <AppIcon name="info" />{{ archivedText }}
    </p>

    <SaidNotes
      :said="said"
      :may-undo="mayChangeNow"
      :outdated="outdated"
      @undo="contacts?.makeMain($event)"
      @retry="readAgain(client.id)"
    />

    <ClientProducts
      :client="client"
      :may-change="mayChangeNow"
      @changed="show"
      @said="said = $event"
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
