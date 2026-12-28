<script setup lang="ts">
// The distributors (CLI-5): every company a client bought a product through, and those added here.
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientInitials from "./ClientInitials.vue";
import NewDistributor from "./NewDistributor.vue";

type Row = components["schemas"]["DistributorRow"];

const session = useSession();
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const state = ref<"loading" | "ready" | "error">("loading");
const rows = ref<Row[]>([]);

const clientsText = (total: number) =>
  total === 1 ? t("distributors.one") : t("distributors.many", { total: String(total) });

/** `quiet`: read again behind the list that is shown, after one was added. */
async function load(quiet = false): Promise<void> {
  if (!quiet) state.value = "loading";
  try {
    const { data } = await api.GET("/api/distributors");
    if (data) rows.value = data.distributors;
    state.value = data ? "ready" : "error";
  } catch {
    state.value = "error";
  }
}

onMounted(() => load());
</script>

<template>
  <div>
    <div
      v-if="mayAdd"
      class="mb-3.5 flex justify-end max-sm:justify-start"
    >
      <NewDistributor @changed="load(true)" />
    </div>
    <LoadingState v-if="state === 'loading'" />
    <ErrorState
      v-else-if="state === 'error'"
      @retry="load()"
    />
    <EmptyState
      v-else-if="rows.length === 0"
      :title="t('distributors.emptyTitle')"
      :text="t('distributors.emptyText')"
    />
    <div
      v-else
      class="card overflow-hidden"
    >
      <table class="w-full text-left text-text">
        <thead class="max-sm:sr-only">
          <tr class="border-b border-fv-line">
            <th class="table-head first:pl-4">
              {{ t("distributors.name") }}
            </th>
            <th class="table-head">
              {{ t("distributors.city") }}
            </th>
            <th class="table-head">
              {{ t("distributors.mainContact") }}
            </th>
            <th class="table-head">
              {{ t("distributors.clients") }}
            </th>
            <th class="table-head">
              <span class="sr-only">{{ t("distributors.actions") }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.id"
            class="border-b border-fv-line last:border-b-0 max-sm:grid max-sm:grid-cols-[1fr_auto] max-sm:py-2"
          >
            <td class="min-w-0 px-3 py-2.5 first:pl-4 max-sm:py-1">
              <span class="flex items-center gap-3">
                <ClientInitials
                  :id="row.id"
                  :name="row.name"
                />
                <span class="min-w-0 break-words">
                  <bdi class="block font-semibold text-ink-strong">{{ row.name }}</bdi>
                  <bdi
                    v-if="row.name_ar"
                    class="block text-sm text-ink-muted"
                  >{{ row.name_ar }}</bdi>
                </span>
              </span>
            </td>
            <td class="px-3 py-2.5 max-sm:col-start-1 max-sm:row-start-2 max-sm:py-0 max-sm:pl-4 max-sm:text-sm">
              <bdi>{{ row.city }}</bdi>
              <span class="sm:hidden">{{ row.city ? " · " : "" }}{{ clientsText(row.clients) }}</span>
            </td>
            <td class="px-3 py-2.5 max-sm:col-start-1 max-sm:row-start-3 max-sm:py-0 max-sm:pl-4 max-sm:text-sm">
              <template v-if="row.contact_name">
                <bdi class="block">{{ row.contact_name }}</bdi>
                <bdi class="block text-sm text-ink-muted max-sm:hidden">{{ row.contact_phone }}</bdi>
              </template>
              <span
                v-else
                class="text-ink-muted"
              >{{ t("distributors.noContact") }}</span>
            </td>
            <td class="px-3 py-2.5 max-sm:hidden">
              {{ row.clients }}
            </td>
            <td class="px-3 py-2.5 pr-4 text-right max-sm:col-start-2 max-sm:row-start-1">
              <RouterLink
                :to="{ name: 'contracts-distributor', params: { id: row.id } }"
                :aria-label="t('distributors.viewLabel', { name: row.name })"
                class="btn btn-outline btn-row"
              >
                {{ t("distributors.view") }}
              </RouterLink>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
