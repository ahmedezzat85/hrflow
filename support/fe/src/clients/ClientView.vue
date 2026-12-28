<script setup lang="ts">
// The page of one client, the same in both apps: sites (only with more than one), contacts and details.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { isNewest, outcome, settled, track } from "./change";
import ClientActions from "./ClientActions.vue";
import { longDate, type ClientPage } from "./client";
import ClientContacts from "./ClientContacts.vue";
import ClientSites from "./ClientSites.vue";
import type { Said } from "./form";

const route = useRoute();
const client = ref<ClientPage | null>(null);
const state = ref<"loading" | "ready" | "missing" | "error">("loading");
const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayChangeNow = computed(() => mayChange.value && !client.value?.archived_at); // an archived client is restored first
const sites = ref<InstanceType<typeof ClientSites> | null>(null);
const contacts = ref<InstanceType<typeof ClientContacts> | null>(null);
const said = ref<Said | null>(null); // what was just changed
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
  said.value = null;
  outdated.value = false;
  const params = { path: { client_id: id } };
  let data: ClientPage | undefined;
  let status = 0;
  try {
    const answer = await track(api.GET("/api/clients/{client_id}", { params, signal: mine.signal }), mine.signal);
    data = answer.data;
    status = answer.response.status;
  } catch {
    // No answer: shown as an error below.
  }
  if (asked !== mine) return;
  client.value = data ?? null;
  state.value = data ? "ready" : status === 404 ? "missing" : "error";
  unsure = false;
  if (data) show(data); // a change made just before may still be on its way
  // For "Opened last". Nothing on the page depends on it.
  if (data) api.POST("/api/clients/{client_id}/opened", { params }).catch(() => undefined);
}

let unsure = false; // the client on the page came together with other answers and may lack one of their changes
const outdated = ref(false); // and it could not be read again
const reading = new Set<string>();

/** A change was saved or read again. Of answers that were on their way together only the first is shown; when all are here,
 * the client is read once more. */
function show(now: ClientPage): void {
  if (client.value?.id !== now.id) return;
  const newest = isNewest(now);
  if (newest || !unsure) client.value = now;
  unsure = !newest;
  if (newest) outdated.value = false;
  else void readAgain(now.id);
}

async function readAgain(id: string): Promise<void> {
  if (reading.has(id)) return;
  reading.add(id);
  outdated.value = false;
  let now: ClientPage | null = null;
  do {
    await settled();
    if (client.value?.id !== id) break;
    const again = await outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: id } } }));
    now = "client" in again ? again.client : null;
  } while (now && !isNewest(now));
  reading.delete(id);
  if (client.value?.id !== id) return;
  if (now) show(now);
  else outdated.value = unsure;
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
      v-if="mayChange"
      :client="client"
      @changed="said = null; show($event)"
      @add-site="sites?.add()"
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

    <div
      role="status"
      data-testid="client-said"
    >
      <div
        v-if="said"
        class="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-fv-area-teal-bg p-4"
      >
        <div class="min-w-0 break-words">
          <p class="font-semibold text-fv-area-teal-ink">
            {{ said.title }}
          </p>
          <p
            v-if="said.text"
            class="text-sm text-text"
          >
            {{ said.text }}
          </p>
        </div>
        <SaveButton
          v-if="said.undo && mayChangeNow"
          @click="contacts?.makeMain(said.undo)"
        >
          {{ t("client.undo") }}
        </SaveButton>
      </div>
    </div>

    <div
      v-if="outdated"
      role="alert"
      class="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-surface p-4"
    >
      {{ t("client.outdated") }}
      <button
        type="button"
        class="font-semibold text-accent-text underline focus-visible:outline-2 focus-visible:outline-accent"
        @click="readAgain(client.id)"
      >
        {{ t("states.retry") }}
      </button>
    </div>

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
