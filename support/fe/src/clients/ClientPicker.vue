<script setup lang="ts">
// Choosing a client in a form: the search box, then the chosen client with "Change" and, only when the client has
// several sites, "Which site?". With one site it is chosen by itself. The new ticket and the new contract use it. A client
// added here is chosen at once, with its optional phone and contact name; `finish` saves what is still typed there.
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import AppIcon from "@/shared/AppIcon.vue";

import AddedDetails from "./AddedDetails.vue";
import type { Chosen, ClientPage } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";

defineProps<{ canAdd?: boolean }>();
const client = defineModel<Chosen | null>("client", { default: null });
const site = defineModel<string | null>("site", { default: null });

const id = useId();
const sites = ref<ClientPage["sites"] | null>(null);
const added = ref<ClientPage | null>(null); // the client, when it was added here
const details = ref<InstanceType<typeof AddedDetails> | null>(null);
const archived = ref(""); // the name of a similar client that cannot be chosen
const failed = ref(false);
const change = ref<HTMLButtonElement | null>(null);
const leaving = ref(false); // "Change" was pressed and what is typed is being saved
const unsaved = ref(false); // that failed: "Change without saving" is offered
const again = ref(false); // the box is back after "Change", so it takes the focus

// The question on its way. A new choice, "Change" or leaving the form drops it, so a late answer never sets a site.
let asked: AbortController | null = null;
function forget(): void {
  asked?.abort();
  asked = null;
}
onBeforeUnmount(forget);

// The client is passed in: right after choosing, the form has not handed the new value back yet.
async function loadSites(wanted: Chosen): Promise<void> {
  forget();
  const mine = (asked = new AbortController());
  failed.value = false;
  let page: ClientPage | undefined;
  try {
    page = (await api.GET("/api/clients/{client_id}", { params: { path: { client_id: wanted.id } },
      signal: mine.signal })).data;
  } catch {
    // Shown as failed below.
  }
  if (asked !== mine) return;
  if (page?.archived_at) { // archived after the search found it
    reset();
    archived.value = page.name;
    return;
  }
  const found = page?.sites;
  sites.value = found ?? null;
  failed.value = !found;
  if (found?.length === 1) site.value = found[0]?.id ?? null;
}

function choose(chosen: Chosen): void {
  archived.value = chosen.archived ? chosen.name : "";
  if (chosen.archived) return;
  client.value = chosen;
  site.value = null;
  sites.value = null;
  void nextTick(() => change.value?.focus());
  void loadSites(chosen);
}

function take(page: ClientPage): void {
  archived.value = page.archived_at ? page.name : ""; // a repeated "Add", and someone archived it in between
  if (page.archived_at) return;
  added.value = page;
  client.value = { id: page.id, name: page.name, archived: false };
  sites.value = page.sites;
  site.value = page.sites[0]?.id ?? null;
  failed.value = false;
  void nextTick(() => change.value?.focus());
}

/** The added client was saved or read again. Archived meanwhile: it stays here with what was typed, but not as active. */
function renew(page: ClientPage): void {
  added.value = page;
  client.value = { id: page.id, name: page.name, archived: page.archived_at !== null };
}

function reset(): void {
  forget();
  added.value = null;
  client.value = null;
  site.value = null;
  unsaved.value = false;
  again.value = true;
}

watch(() => details.value?.pending, (pending) => {
  if (!pending) unsaved.value = false;
});

/** "Change" first saves what is typed for the added client. When that fails, the person decides. */
async function leave(): Promise<void> {
  if (leaving.value) return;
  const from = client.value?.id;
  leaving.value = true;
  const done = (await details.value?.finish()) ?? true;
  leaving.value = false;
  if (client.value?.id !== from) return;
  if (done) reset();
  else unsaved.value = true;
}

/** False: a phone or contact name typed here is not saved, and the form should wait. */
defineExpose({ finish: async () => (await details.value?.finish()) ?? true });
</script>

<template>
  <div v-if="!client">
    <ClientSearchBox
      :focus="again"
      :can-add="canAdd"
      @added="take"
      @choose="choose"
    />
    <p
      v-if="archived"
      role="alert"
      class="mt-2 text-sm text-text"
    >
      {{ t("clientSearch.isArchived", { name: archived }) }}
    </p>
  </div>
  <div v-else>
    <div class="flex flex-wrap items-center gap-3 rounded-lg border border-border p-3">
      <ClientInitials
        :id="client.id"
        :name="client.name"
      />
      <span :class="['min-w-0 flex-1', added ? 'max-sm:basis-[calc(100%-4rem)]' : '']">
        <bdi class="block truncate font-semibold text-ink-strong">{{ client.name }}</bdi>
        <span
          v-if="added"
          class="block text-sm text-ink-muted"
        >{{ t("clientSearch.carryOn") }}</span>
      </span>
      <span
        v-if="added"
        class="flex items-center gap-1 rounded-full bg-fv-area-teal-bg px-2.5 py-1 text-xs font-semibold text-fv-area-teal-ink"
      ><AppIcon name="check" />{{ t("clientSearch.wasAdded") }}</span>
      <button
        ref="change"
        type="button"
        class="rounded-lg px-3 py-1.5 font-semibold text-accent-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="leave"
      >
        {{ t("clientSearch.change") }}
      </button>
    </div>
    <AddedDetails
      v-if="added"
      ref="details"
      :key="added.id"
      class="mt-3"
      :client="added"
      @changed="renew"
    />
    <p
      v-if="added && unsaved"
      role="alert"
      class="mt-3 text-sm text-text"
      data-testid="change-unsaved"
    >
      {{ t("clientSearch.changeUnsaved") }}
      <button
        type="button"
        data-discards
        class="font-semibold text-accent-text underline focus-visible:outline-2 focus-visible:outline-accent"
        @click="reset"
      >
        {{ t("clientSearch.changeAnyway") }}
      </button>
    </p>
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
