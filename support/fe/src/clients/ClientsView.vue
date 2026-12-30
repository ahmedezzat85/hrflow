<script setup lang="ts">
// The Clients page of Contracts: the search box, and under it the clients with a contract or a proposed deal
// (CON-1c) until something is typed. All others are found by search.
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";
import SitesList from "@/systems/SitesList.vue";

import { dateText } from "@/contracts/contract";

import type { Chosen } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";
import NewClient from "./NewClient.vue";

const router = useRouter();
const route = useRoute();
const session = useSession();
// The tab is in the address, so that a link can open the list of sites (SYS-5a).
const maySeeSites = computed(() => session.person?.permissions.has("desk.ticket.read") ?? false);
const onSites = computed(() => maySeeSites.value && route.query.tab === "sites");
const TABS = [["clients", "clients.tabClients"], ["sites", "clients.tabSites"]] as const;
function show(tab: "clients" | "sites"): void {
  void router.replace({ query: tab === "sites" ? { tab } : {} });
}
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const text = ref("");
const state = ref<"loading" | "ready" | "error">("loading");
const mayRead = computed(() => session.person?.permissions.has("contracts.agreement.read") ?? false);
const listed = ref<components["schemas"]["DealClients"]>({ total: 0, rows: [] });
const typing = computed(() => text.value.trim() !== "");

async function load(): Promise<void> {
  if (!mayRead.value) return;
  state.value = "loading";
  try {
    const { data } = await api.GET("/api/agreements/clients");
    listed.value = data ?? { total: 0, rows: [] };
    state.value = data ? "ready" : "error";
  } catch {
    state.value = "error";
  }
}

type Row = components["schemas"]["DealClient"];

/** "C-0298 · until 30 Jun 2027", or when a deal is to be followed up. */
function said(row: Row): string {
  if (row.stands === "contract") {
    return row.until ? t("clients.standing.until", { number: row.number, date: dateText(row.until, "long") }) : row.number;
  }
  return row.follow_up_on ? t("clients.standing.followUp", { date: dateText(row.follow_up_on, "long") }) : row.number;
}

function choose(client: Pick<Chosen, "id">): void {
  void router.push({ name: "contracts-client", params: { id: client.id } });
}

onMounted(load);
</script>

<template>
  <div>
    <div
      v-if="maySeeSites"
      class="mb-3 flex flex-wrap items-start justify-between gap-2"
    >
      <div
        role="group"
        :aria-label="t('clients.show')"
        class="flex gap-1 card p-1"
      >
        <button
          v-for="[tab, label] in TABS"
          :key="tab"
          type="button"
          :class="['btn btn-row', onSites === (tab === 'sites') ? 'bg-brand-wash text-brand-ink' : 'btn-quiet']"
          :aria-pressed="onSites === (tab === 'sites') ? 'true' : 'false'"
          @click="show(tab)"
        >
          {{ t(label) }}
        </button>
      </div>
      <NewClient
        v-if="mayAdd && onSites"
        @open="choose"
      />
    </div>
    <SitesList v-if="onSites" />
    <!-- A toolbar over the table, as on HRFlow's pages: the top bar already names the page. -->
    <div
      v-if="!onSites"
      class="flex flex-wrap items-start justify-between gap-2"
    >
      <ClientSearchBox
        v-model="text"
        :recent="false"
        class="w-full max-w-md"
        label-hidden
        compact
        can-add
        @added="choose"
        @choose="choose"
      />
      <NewClient
        v-if="mayAdd"
        @open="choose"
      />
    </div>
    <div
      v-if="!onSites && !typing && mayRead"
      class="mt-3.5"
    >
      <LoadingState v-if="state === 'loading'" />
      <ErrorState
        v-else-if="state === 'error'"
        @retry="load"
      />
      <EmptyState
        v-else-if="listed.rows.length === 0"
        :title="t('clients.emptyTitle')"
        :text="t('clients.emptyText')"
      />
      <section
        v-else
        class="card overflow-hidden"
        aria-labelledby="with-deals"
      >
        <h3
          id="with-deals"
          class="card-title px-4 pb-1 pt-3.5"
        >
          {{ t("clients.withDeals") }}
        </h3>
        <table class="w-full text-left text-text">
          <thead class="max-sm:sr-only">
            <tr class="border-b border-fv-line">
              <th class="table-head first:pl-4">
                {{ t("clients.client") }}
              </th>
              <th class="table-head">
                {{ t("clients.stands") }}
              </th>
              <th class="table-head">
                {{ t("clients.mainContact") }}
              </th>
              <th class="table-head">
                <span class="sr-only">{{ t("clients.actions") }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="client in listed.rows"
              :key="client.client_id"
              class="border-b border-fv-line last:border-b-0 max-sm:grid max-sm:grid-cols-[1fr_auto] max-sm:py-2"
            >
              <td class="min-w-0 px-3 py-2.5 first:pl-4 max-sm:py-1">
                <span class="flex items-center gap-3">
                  <ClientInitials
                    :id="client.client_id"
                    :name="client.name"
                  />
                  <span class="min-w-0 wrap-anywhere">
                    <bdi class="block font-semibold text-ink-strong">{{ client.name }}</bdi>
                    <bdi
                      v-if="client.name_ar"
                      class="block text-sm text-ink-muted"
                    >{{ client.name_ar }}</bdi>
                    <bdi
                      v-if="client.city"
                      class="block text-sm text-ink-muted"
                    >{{ client.city }}</bdi>
                  </span>
                </span>
              </td>
              <td class="px-3 py-2.5 max-sm:col-span-2 max-sm:row-start-2 max-sm:py-0 max-sm:pl-4">
                <span
                  :class="['flex items-center gap-1.5 font-semibold',
                           client.stands === 'contract' ? 'text-fv-area-green-ink' : 'text-fv-area-ochre-ink']"
                >
                  <AppIcon :name="client.stands === 'contract' ? 'check' : 'clock'" />
                  {{ t(`clients.standing.${client.stands}`) }}
                </span>
                <span class="block text-sm text-ink-muted">{{ said(client) }}</span>
              </td>
              <td class="px-3 py-2.5 wrap-anywhere max-sm:col-span-2 max-sm:row-start-3 max-sm:py-0 max-sm:pl-4 max-sm:text-sm">
                <bdi>{{ client.main_contact }}</bdi>
              </td>
              <td class="px-3 py-2.5 pr-4 text-right max-sm:col-start-2 max-sm:row-start-1">
                <RouterLink
                  :to="{ name: 'contracts-client', params: { id: client.client_id } }"
                  :aria-label="t('clients.viewLabel', { name: client.name })"
                  class="btn btn-outline btn-row"
                >
                  {{ t("clients.view") }}
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
      <p
        v-if="state === 'ready'"
        class="mt-3 text-sm text-ink-muted"
      >
        <template v-if="listed.total > listed.rows.length">
          {{ t("clients.firstShown", { shown: String(listed.rows.length), total: String(listed.total) }) }}
        </template>
        {{ t("clients.others") }}
      </p>
    </div>
  </div>
</template>
