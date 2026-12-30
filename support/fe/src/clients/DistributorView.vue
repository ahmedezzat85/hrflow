<script setup lang="ts">
// The page of one distributor (CLI-5): its contacts and the clients that bought through it. It is a client record, so it
// is edited here as on the client page, and "Open as client" shows the rest.
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ClientContacts from "./ClientContacts.vue";
import DistributorUnpaid from "./DistributorUnpaid.vue";
import ClientEdit from "./ClientEdit.vue";
import ClientInitials from "./ClientInitials.vue";
import { useClientPage } from "./page";
import SaidNotes from "./SaidNotes.vue";

type Bought = components["schemas"]["BoughtThrough"];

const route = useRoute();
const session = useSession();
const id = () => String(route.params.id ?? "");
const { client, state, said, outdated, load, show, readAgain } = useClientPage(id);
const mayChange = computed(
  () => (session.person?.permissions.has("contracts.client.write") ?? false) && !client.value?.archived_at);
const edit = ref<InstanceType<typeof ClientEdit> | null>(null);
const contacts = ref<InstanceType<typeof ClientContacts> | null>(null);

const bought = ref<Bought | null>(null);
const failed = ref(false);
async function loadBought(of: string): Promise<void> {
  bought.value = null;
  failed.value = false;
  let data: Bought | undefined;
  try {
    data = (await api.GET("/api/distributors/{client_id}", { params: { path: { client_id: of } } })).data;
  } catch {
    // No answer: shown as an error below.
  }
  if (of !== id()) return;
  bought.value = data ?? null;
  failed.value = !data;
}
watch(id, (now) => now && void loadBought(now), { immediate: true });

const under = computed(() => [client.value?.city, client.value?.phone,
  bought.value?.also_client ? t("distributors.alsoClient") : ""].filter(Boolean));
const total = computed(() => (bought.value?.clients === 1
  ? t("distributors.one")
  : t("distributors.many", { total: String(bought.value?.clients ?? 0) })));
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
    @retry="load(id()); loadBought(id())"
  />
  <div
    v-else
    class="text-text"
    data-testid="distributor-page"
  >
    <nav
      :aria-label="t('client.trail')"
      class="mb-3 truncate text-sm text-ink-muted"
    >
      <RouterLink
        :to="{ name: 'contracts-distributors' }"
        class="link"
      >
        {{ t("menu.distributors") }}
      </RouterLink>
      <span aria-hidden="true"> › </span><bdi>{{ client.name }}</bdi>
    </nav>
    <div class="mb-3 flex flex-wrap gap-2 sm:float-right sm:ml-4">
      <RouterLink
        :to="{ name: 'contracts-client', params: { id: client.id } }"
        class="btn btn-outline"
      >
        {{ t("distributors.openClient") }}
      </RouterLink>
      <button
        v-if="mayChange"
        type="button"
        class="btn btn-fill"
        @click="edit?.open()"
      >
        {{ t("client.edit") }}
      </button>
    </div>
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
        v-for="(part, i) in under"
        :key="i"
      >
        <template v-if="i > 0">
          ·
        </template><bdi>{{ part }}</bdi>
      </template>
    </p>

    <SaidNotes
      :said="said"
      :may-undo="mayChange"
      :outdated="outdated"
      @undo="contacts?.makeMain($event)"
      @retry="readAgain(client.id)"
    />
    <ClientContacts
      ref="contacts"
      :client="client"
      :may-change="mayChange"
      @changed="show"
      @said="said = $event"
    />

    <section
      class="mt-5 card overflow-hidden"
      aria-labelledby="bought-through"
    >
      <h3
        id="bought-through"
        class="card-title flex items-center gap-2.5 px-4 pb-2 pt-3.5"
      >
        <span
          aria-hidden="true"
          class="tile bg-fv-area-orange-bg text-fv-area-orange-ink"
        ><AppIcon name="distributors" /></span>
        {{ t("distributors.bought") }}
      </h3>
      <ErrorState
        v-if="failed"
        @retry="loadBought(client.id)"
      />
      <p
        v-else-if="!bought"
        role="status"
        class="px-4 pb-4 text-ink-muted"
      >
        {{ t("clientSearch.searching") }}
      </p>
      <p
        v-else-if="bought.lines.length === 0"
        class="px-4 pb-4 text-ink-muted"
      >
        {{ t("distributors.noneBought") }}
      </p>
      <template v-else>
        <table class="w-full text-left text-text">
          <thead class="max-sm:sr-only">
            <tr class="border-b border-fv-line">
              <th class="table-head first:pl-4">
                {{ t("distributors.client") }}
              </th>
              <th class="table-head">
                {{ t("distributors.product") }}
              </th>
              <th class="table-head">
                <span class="sr-only">{{ t("distributors.actions") }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="line in bought.lines"
              :key="line.id"
              class="border-b border-fv-line max-sm:grid max-sm:grid-cols-[1fr_auto] max-sm:py-2"
            >
              <td class="min-w-0 px-3 py-2.5 first:pl-4 max-sm:py-1">
                <span class="flex items-center gap-3">
                  <ClientInitials
                    :id="line.client_id"
                    :name="line.client_name"
                  />
                  <span class="min-w-0 break-words">
                    <bdi class="block font-semibold text-ink-strong">{{ line.client_name }}</bdi>
                    <bdi
                      v-if="line.city || line.site"
                      class="block text-sm text-ink-muted"
                    >{{ [line.city, line.site].filter(Boolean).join(" · ") }}</bdi>
                  </span>
                </span>
              </td>
              <td class="min-w-0 break-words px-3 py-2.5 max-sm:col-span-2 max-sm:row-start-2 max-sm:py-0 max-sm:pl-4 max-sm:text-sm">
                <bdi>{{ line.product_name }}</bdi>
              </td>
              <td class="px-3 py-2.5 pr-4 text-right max-sm:col-start-2 max-sm:row-start-1">
                <RouterLink
                  :to="{ name: 'contracts-client', params: { id: line.client_id } }"
                  :aria-label="t('distributors.viewClientLabel', { name: line.client_name })"
                  class="btn btn-outline btn-row"
                >
                  {{ t("distributors.view") }}
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="px-4 py-2.5 text-sm text-ink-muted">
          {{ total }}
        </p>
      </template>
    </section>
    <DistributorUnpaid :client-id="client.id" />
    <ClientEdit
      ref="edit"
      :client="client"
      @changed="show"
    />
  </div>
</template>
