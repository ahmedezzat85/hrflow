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
  <div class="mx-auto max-w-6xl">
    <div
      v-if="mayAdd"
      class="float-right ml-3"
    >
      <NewClient @open="choose" />
    </div>
    <h2 class="text-lg font-bold text-ink-strong">
      {{ t("clients.title") }}
    </h2>
    <p class="mb-5 text-sm text-ink-muted">
      {{ t("clients.text") }}
    </p>
    <ClientSearchBox
      v-model="text"
      :recent="false"
      class="max-w-2xl"
      can-add
      @added="choose"
      @choose="choose"
    />
    <div
      v-if="!typing"
      class="mt-5"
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
        class="rounded-xl border border-border bg-surface p-4"
        aria-labelledby="added-last"
      >
        <h3
          id="added-last"
          class="mb-3 font-bold text-ink-strong"
        >
          {{ t("clients.addedLast") }}
        </h3>
        <table class="w-full text-left text-text">
          <thead class="text-sm text-ink-label max-sm:sr-only">
            <tr class="border-b border-border">
              <th class="px-2 py-2 font-semibold">
                {{ t("clients.client") }}
              </th>
              <th class="px-2 py-2 font-semibold">
                {{ t("clients.city") }}
              </th>
              <th class="px-2 py-2 font-semibold">
                {{ t("clients.added") }}
              </th>
              <th class="px-2 py-2">
                <span class="sr-only">{{ t("clients.actions") }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="client in added"
              :key="client.id"
              class="border-b border-border last:border-b-0 max-sm:grid max-sm:grid-cols-[1fr_auto] max-sm:py-2"
            >
              <td class="min-w-0 px-2 py-2.5 max-sm:py-1">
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
              <td class="px-2 py-2.5 max-sm:col-start-1 max-sm:row-start-2 max-sm:py-0 max-sm:text-sm">
                {{ client.city }}
              </td>
              <td class="px-2 py-2.5 max-sm:col-start-1 max-sm:row-start-3 max-sm:py-0 max-sm:text-sm">
                {{ shortDate(client.added_at) }}<template v-if="client.added_by">
                  · {{ client.added_by }}
                </template>
              </td>
              <td class="px-2 py-2.5 text-right max-sm:col-start-2 max-sm:row-start-1">
                <RouterLink
                  :to="{ name: 'contracts-client', params: { id: client.id } }"
                  :aria-label="t('clients.viewLabel', { name: client.name })"
                  class="inline-block rounded-lg border border-field-outline px-3 py-1.5 font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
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
