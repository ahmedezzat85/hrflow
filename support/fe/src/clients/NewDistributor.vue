<script setup lang="ts">
// "New distributor" (CLI-5): search first, because it may already be a client. An existing company is made a distributor;
// a new name is saved at once as one, and its phone and contact name can follow.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import AddedDetails from "./AddedDetails.vue";
import { outcome } from "./change";
import type { ClientPage } from "./client";
import ClientInitials from "./ClientInitials.vue";
import ClientSearchBox from "./ClientSearchBox.vue";

type Company = { id: string; name: string; city: string | null };

const emit = defineEmits<{ changed: [] }>();

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const details = ref<InstanceType<typeof AddedDetails> | null>(null);
const typed = ref("");
const chosen = ref<Company | null>(null);
const added = ref<ClientPage | null>(null); // a new company, saved and already a distributor
const isNew = ref(false);
const busy = ref(false);
const problem = ref("");
const archived = ref(""); // the name of a client that cannot be chosen
let turn = 0; // an answer that arrives after the window was closed changes nothing on it

const note = computed(() => {
  if (added.value) return t("distributors.saved");
  return [chosen.value?.city, isNew.value ? "" : t("distributors.staysClient")].filter(Boolean).join(" · ");
});

function change(): void {
  turn += 1;
  chosen.value = added.value = null;
  isNew.value = busy.value = false;
  typed.value = problem.value = archived.value = "";
}

function open(): void {
  change();
  void dialog.value?.open();
}

function choose(company: { id: string; name: string; city?: string | null; archived?: boolean }): void {
  if (company.archived) {
    archived.value = company.name;
    return;
  }
  archived.value = "";
  chosen.value = { id: company.id, name: company.name, city: company.city ?? null };
}

async function make(): Promise<void> {
  const company = chosen.value;
  if (!company || busy.value) return;
  const mine = turn;
  busy.value = true;
  problem.value = "";
  const done = await outcome(api.POST("/api/distributors/{client_id}", { params: { path: { client_id: company.id } } }));
  if ("client" in done) emit("changed");
  if (mine !== turn) return;
  busy.value = false;
  if (!("client" in done)) problem.value = "problem" in done ? done.problem : t("client.failed");
  else if (isNew.value) added.value = done.client;
  else dialog.value?.close();
}

/** The search box saved a new company: it was added here, so it is made a distributor without another press. */
function onAdded(page: ClientPage): void {
  choose({ ...page, archived: page.archived_at !== null });
  isNew.value = chosen.value !== null;
  void make();
}

async function done(): Promise<void> {
  if (details.value && !(await details.value.finish())) return;
  emit("changed");
  dialog.value?.close();
}
</script>

<template>
  <SaveButton
    primary
    aria-haspopup="dialog"
    data-testid="new-distributor"
    @click="open"
  >
    {{ t("distributors.new") }}
  </SaveButton>
  <AppDialog
    ref="dialog"
    icon="distributors"
    :title="t('distributors.new')"
    :text="t('distributors.newText')"
    @closed="turn += 1"
  >
    <NotSaved
      v-if="problem"
      class="mb-4"
      :title="t('client.notSaved')"
      :text="problem"
    />
    <div
      v-if="chosen"
      class="flex items-center gap-3 rounded-lg border border-fv-line bg-bg-subtle px-3 py-2.5"
      data-testid="chosen-company"
    >
      <ClientInitials
        :id="chosen.id"
        :name="chosen.name"
      />
      <span class="min-w-0 grow">
        <bdi class="block break-words font-semibold text-ink-strong">{{ chosen.name }}</bdi>
        <span class="block text-sm text-ink-muted">{{ note }}</span>
      </span>
      <button
        type="button"
        class="btn btn-quiet"
        @click="change"
      >
        {{ t("distributors.change") }}
      </button>
    </div>
    <template v-else>
      <ClientSearchBox
        v-model="typed"
        focus
        can-add
        :recent="false"
        :label="t('distributors.company')"
        :note="t('distributors.alreadyClient')"
        @added="onAdded"
        @choose="choose"
      />
      <p
        v-if="archived"
        role="alert"
        class="mt-2 text-sm text-text"
      >
        {{ t("clientSearch.isArchived", { name: archived }) }}
      </p>
    </template>
    <AddedDetails
      v-if="added"
      ref="details"
      :key="added.id"
      :client="added"
      class="mt-4"
      @changed="emit('changed')"
    />
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        data-discards
        @click="dialog?.close()"
      >
        {{ t("client.cancel") }}
      </button>
      <SaveButton
        v-if="added"
        primary
        @click="done"
      >
        {{ t("distributors.done") }}
      </SaveButton>
      <SaveButton
        v-else-if="chosen"
        primary
        :disabled="busy"
        @click="make"
      >
        {{ t("distributors.make") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
