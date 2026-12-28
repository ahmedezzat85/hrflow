<script setup lang="ts">
// "New client" on the Clients page (D-086): a window with only the name. Clients that look like it are listed while typing;
// they are only a hint. The rest is filled in on the client's page.
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import { useAdding, useSimilar } from "./adding";
import { isName, type Chosen } from "./client";
import ClientInitials from "./ClientInitials.vue";

const emit = defineEmits<{ open: [client: Pick<Chosen, "id">] }>();

const PAUSE_MS = 250;
const id = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const name = ref("");
const busy = ref(false);
const problem = ref("");
const add = useAdding();
const { similar, look, forget } = useSimilar();
let turn = 0; // an answer that arrives after the window was closed opens nothing
let timer: ReturnType<typeof setTimeout> | undefined;

function stop(): void {
  turn += 1;
  clearTimeout(timer);
  forget();
}
onBeforeUnmount(stop);

watch(name, (now) => {
  clearTimeout(timer);
  if (!isName(now)) return forget();
  timer = setTimeout(async () => {
    const found = await look(now.trim());
    if (found) similar.value = found;
  }, PAUSE_MS);
});

async function open(): Promise<void> {
  name.value = problem.value = "";
  busy.value = false;
  await dialog.value?.open();
  document.getElementById(`${id}-name`)?.focus();
}

function show(client: Pick<Chosen, "id">): void {
  dialog.value?.close();
  emit("open", client);
}

async function save(): Promise<void> {
  if (busy.value) return;
  const mine = turn;
  busy.value = true;
  problem.value = "";
  const done = await add(name.value.trim());
  if (mine !== turn) return;
  busy.value = false;
  if ("client" in done) return show(done.client);
  await nextTick();
  problem.value = "problem" in done ? done.problem : t("client.failed");
}
</script>

<template>
  <SaveButton
    primary
    aria-haspopup="dialog"
    data-testid="new-client"
    @click="open"
  >
    {{ t("clients.new") }}
  </SaveButton>
  <AppDialog
    ref="dialog"
    icon="clients"
    :title="t('clients.new')"
    :text="t('clients.newText')"
    @closed="stop"
  >
    <form
      :id="`${id}-form`"
      @submit.prevent="save"
    >
      <NotSaved
        v-if="problem"
        class="mb-5"
        :title="t('clients.notAdded')"
        :text="problem"
      />
      <label
        :for="`${id}-name`"
        class="mb-1 block text-sm font-semibold text-ink-label"
      >
        {{ t("clients.newName") }}
        <span class="ml-1 text-xs font-normal text-ink-muted">{{ t("client.required") }}</span>
      </label>
      <input
        :id="`${id}-name`"
        v-model="name"
        name="name"
        type="text"
        dir="auto"
        required
        maxlength="255"
        autocomplete="off"
        spellcheck="false"
        :readonly="busy"
        :placeholder="t('clients.newHint')"
        class="block w-full rounded-lg border border-field-outline bg-surface px-3 py-2 text-text placeholder:text-ink-muted focus-visible:outline-2 focus-visible:outline-accent"
      >
    </form>
    <p
      role="status"
      :class="similar.length > 0 ? 'mb-1 mt-5 text-sm font-semibold text-ink-label' : 'sr-only'"
    >
      {{ similar.length > 0 ? t("clients.oneOfThese") : "" }}
    </p>
    <ul data-testid="one-of-these">
      <li
        v-for="client in similar"
        :key="client.id"
      >
        <button
          type="button"
          class="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          @click="show(client)"
        >
          <ClientInitials
            :id="client.id"
            :name="client.name"
          />
          <span class="min-w-0 grow">
            <bdi class="block break-words font-semibold text-ink-strong">{{ client.name }}</bdi>
            <span class="block text-sm text-ink-muted">{{
              [client.city, client.archived ? t("client.archived") : ""].filter(Boolean).join(" · ")
            }}</span>
          </span>
        </button>
      </li>
    </ul>
    <template #buttons>
      <button
        type="button"
        class="rounded-lg px-4 py-2 font-semibold text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
        @click="dialog?.close()"
      >
        {{ t("client.cancel") }}
      </button>
      <SaveButton
        type="submit"
        :form="`${id}-form`"
        primary
        :disabled="busy"
      >
        {{ t("clients.add") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
