<script setup lang="ts">
// The Clients page of Contracts: the search box, and under it the clients added last until something is typed.
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { shortDate, type Chosen } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";
import NewClient from "./NewClient.vue";

const router = useRouter();
const session = useSession();
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const text = ref("");
const state = ref<"loading" | "ready" | "error">("loading");
const added = ref<components["schemas"]["AddedClient"][]>([]);
const typing = computed(() => text.value.trim() !== "");

async function load(): Promise<void> {
  state.value = "loading";
  try {
    const { data } = await api.GET("/api/clients/added-last");
    added.value = data ?? [];
    state.value = data ? "ready" : "error";
  } catch {
    state.value = "error";
  }
}

function choose(client: Pick<Chosen, "id">): void {
  void router.push({ name: "contracts-client", params: { id: client.id } });
}

onMounted(load);
</script>

<template>
  <div>
    <!-- A toolbar over the table, as on HRFlow's pages: the top bar already names the page. -->
    <div class="flex flex-wrap items-start justify-between gap-2">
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
      v-if="!typing"
      class="mt-3.5"
    >
      <LoadingState v-if="state === 'loading'" />
      <ErrorState
        v-else-if="state === 'error'"
        @retry="load"
      />
      <EmptyState
        v-else-if="added.length === 0"
        :title="t('clients.emptyTitle')"
        :text="t('clients.emptyText')"
      />
      <section
        v-else
        class="card overflow-hidden"
        aria-labelledby="added-last"
      >
        <h3
          id="added-last"
          class="card-title px-4 pb-1 pt-3.5"
        >
          {{ t("clients.addedLast") }}
        </h3>
        <table class="w-full text-left text-text">
          <thead class="max-sm:sr-only">
            <tr class="border-b border-fv-line">
              <th class="table-head first:pl-4">
                {{ t("clients.client") }}
              </th>
              <th class="table-head first:pl-4">
                {{ t("clients.city") }}
              </th>
              <th class="table-head first:pl-4">
                {{ t("clients.added") }}
              </th>
              <th class="table-head">
                <span class="sr-only">{{ t("clients.actions") }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="client in added"
              :key="client.id"
              class="border-b border-fv-line last:border-b-0 max-sm:grid max-sm:grid-cols-[1fr_auto] max-sm:py-2"
            >
              <td class="min-w-0 px-3 py-2.5 first:pl-4 max-sm:py-1">
                <span class="flex items-center gap-3">
                  <ClientInitials
                    :id="client.id"
                    :name="client.name"
                  />
                  <span class="min-w-0 break-words">
                    <bdi class="block font-semibold text-ink-strong">{{ client.name }}</bdi>
                    <bdi
                      v-if="client.name_ar"
                      class="block text-sm text-ink-muted"
                    >{{ client.name_ar }}</bdi>
                  </span>
                </span>
              </td>
              <td class="px-3 py-2.5 max-sm:col-start-1 max-sm:pl-4 max-sm:row-start-2 max-sm:py-0 max-sm:text-sm">
                {{ client.city }}
              </td>
              <td class="px-3 py-2.5 max-sm:col-start-1 max-sm:pl-4 max-sm:row-start-3 max-sm:py-0 max-sm:text-sm">
                {{ shortDate(client.added_at) }}<template v-if="client.added_by">
                  · {{ client.added_by }}
                </template>
              </td>
              <td class="px-3 py-2.5 pr-4 text-right max-sm:col-start-2 max-sm:row-start-1">
                <RouterLink
                  :to="{ name: 'contracts-client', params: { id: client.id } }"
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
    </div>
  </div>
</template>
