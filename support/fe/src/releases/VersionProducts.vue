<script setup lang="ts">
// The products that have versions, each with its current one (SYS-1): for Support Desk's settings, and for a person
// who keeps versions without reading Contracts' clients.
import { onMounted, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";
import NoAccessState from "@/shared/states/NoAccessState.vue";

import ReleasePanel from "./ReleasePanel.vue";

const props = defineProps<{ home: string }>();

type Row = components["schemas"]["VersionProduct"];

const products = ref<Row[]>([]);
const view = ref<"loading" | "ready" | "error" | "no-access">("loading");
const panel = ref<InstanceType<typeof ReleasePanel> | null>(null);

const nameOf = (product: Row) => product.name.trim() || product.code.trim() || t("products.noName");

async function read(): Promise<void> {
  try {
    const { data, response } = await api.GET("/api/desk/products");
    if (data) {
      products.value = data.products;
      view.value = "ready";
      return;
    }
    view.value = response.status === 403 ? "no-access" : "error";
  } catch {
    view.value = "error";
  }
}

function load(): void {
  view.value = "loading";
  void read();
}

onMounted(read);
</script>

<template>
  <div class="mb-4">
    <h2 class="text-lg">
      {{ t("products.heading") }}
    </h2>
    <p class="text-sm text-ink-muted">
      {{ t("versions.intro") }}
    </p>
  </div>
  <LoadingState v-if="view === 'loading'" />
  <NoAccessState
    v-else-if="view === 'no-access'"
    :home-href="props.home"
  />
  <ErrorState
    v-else-if="view === 'error'"
    @retry="load"
  />
  <EmptyState
    v-else-if="!products.length"
    :title="t('versions.noProductsTitle')"
    :text="t('versions.noProductsText')"
  />
  <ul
    v-else
    class="card divide-y divide-fv-line overflow-hidden"
  >
    <li
      v-for="product in products"
      :key="product.id"
      :data-product="product.id"
      class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5"
    >
      <button
        type="button"
        class="link min-w-0 text-left wrap-anywhere"
        @click="panel?.open({ id: product.id, name: nameOf(product) })"
      >
        <bdi>{{ nameOf(product) }}</bdi>
      </button>
      <span class="text-sm text-ink-muted">
        {{ product.current ? t("versions.currentIs", { number: product.current }) : t("versions.emptyTitle") }}
      </span>
    </li>
  </ul>
  <ReleasePanel
    ref="panel"
    @changed="read"
  />
</template>
