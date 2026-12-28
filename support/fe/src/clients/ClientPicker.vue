<script setup lang="ts">
// Choosing a client in a form: the search box, then the chosen client with "Change" and, only when the client has
// several sites, "Which site?". With one site it is chosen by itself. The new ticket and the new contract use it.
import { nextTick, onBeforeUnmount, ref, useId } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import type { ClientPage, ClientRow, NewClient } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";

defineProps<{ canAdd?: boolean }>();
defineEmits<{ add: [client: NewClient] }>();
const client = defineModel<ClientRow | null>("client", { default: null });
const site = defineModel<string | null>("site", { default: null });

const id = useId();
const sites = ref<ClientPage["sites"] | null>(null);
const failed = ref(false);
const change = ref<HTMLButtonElement | null>(null);
const again = ref(false); // the box is back after "Change", so it takes the focus

// The question on its way. A new choice, "Change" or leaving the form drops it, so a late answer never sets a site.
let asked: AbortController | null = null;
function forget(): void {
  asked?.abort();
  asked = null;
}
onBeforeUnmount(forget);

// The client is passed in: right after choosing, the form has not handed the new value back yet.
async function loadSites(wanted: ClientRow): Promise<void> {
  forget();
  const mine = (asked = new AbortController());
  failed.value = false;
  let found: ClientPage["sites"] | undefined;
  try {
    found = (await api.GET("/api/clients/{client_id}", { params: { path: { client_id: wanted.id } },
      signal: mine.signal })).data?.sites;
  } catch {
    // Shown as failed below.
  }
  if (asked !== mine) return;
  sites.value = found ?? null;
  failed.value = !found;
  if (found?.length === 1) site.value = found[0]?.id ?? null;
}

function choose(chosen: ClientRow): void {
  client.value = chosen;
  site.value = null;
  sites.value = null;
  void nextTick(() => change.value?.focus());
  void loadSites(chosen);
}

function clear(): void {
  forget();
  client.value = null;
  site.value = null;
  again.value = true;
}
</script>

<template>
  <ClientSearchBox
    v-if="!client"
    :focus="again"
    :can-add="canAdd"
    @add="$emit('add', $event)"
    @choose="choose"
  />
  <div v-else>
    <div class="flex items-center gap-3 rounded-lg border border-border p-3">
      <ClientInitials
        :id="client.id"
        :name="client.name"
      />
      <bdi class="min-w-0 grow truncate font-semibold text-ink-strong">{{ client.name }}</bdi>
      <button
        ref="change"
        type="button"
        class="rounded-lg px-3 py-1.5 font-semibold text-accent-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="clear"
      >
        {{ t("clientSearch.change") }}
      </button>
    </div>
    <p
      v-if="failed"
      role="alert"
      class="mt-3 text-sm text-text"
    >
      {{ t("clientSearch.sitesFailed") }}
      <button
        type="button"
        class="font-semibold text-accent-text underline focus-visible:outline-2 focus-visible:outline-accent"
        @click="loadSites(client)"
      >
        {{ t("states.retry") }}
      </button>
    </p>
    <p
      v-else-if="!sites"
      role="status"
      class="mt-3 text-sm text-ink-muted"
    >
      {{ t("clientSearch.sitesLoading") }}
    </p>
    <fieldset
      v-else-if="sites.length > 1"
      class="mt-4"
    >
      <legend class="text-sm font-semibold text-ink-label">
        {{ t("clientSearch.whichSite") }}
      </legend>
      <label
        v-for="s in sites"
        :key="s.id"
        class="mt-2 flex items-center gap-2 text-text"
      >
        <input
          v-model="site"
          type="radio"
          :name="`${id}-site`"
          :value="s.id"
          class="accent-accent"
        ><bdi>{{ s.name }}</bdi>
      </label>
    </fieldset>
  </div>
</template>
