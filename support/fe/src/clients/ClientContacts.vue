<script setup lang="ts">
// The contacts of a client, their changes, and which one is the main contact.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import { useAction } from "./change";
import type { ClientPage } from "./client";
import ContactForm from "./ContactForm.vue";
import type { Said } from "./form";

type Contact = ClientPage["contacts"][number];

const props = defineProps<{ client: ClientPage; mayChange: boolean }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const ROW_BUTTON = "rounded-lg border border-field-outline bg-surface px-3 py-1.5 text-sm font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

const severalSites = computed(() => props.client.sites.length > 1);
const columns = computed(() => (severalSites.value
  ? props.mayChange ? "md:grid-cols-[2fr_1.5fr_2fr_1fr_auto]" : "md:grid-cols-4"
  : props.mayChange ? "md:grid-cols-[2fr_1.5fr_2fr_auto]" : "md:grid-cols-3"));
const form = ref<InstanceType<typeof ContactForm> | null>(null);
const question = ref<InstanceType<typeof ArchiveQuestion> | null>(null);
const asked = ref<Contact | null>(null);
const { busy, problem, run } = useAction((client) => emit("changed", client));
const { busy: mainBusy, problem: mainProblem, run: runMain } = useAction((client) => emit("changed", client));

function ask(contact: Contact): void {
  asked.value = contact;
  problem.value = "";
  void question.value?.open();
}

async function archive(): Promise<void> {
  const { id, name, version } = props.client.contacts.find((contact) => contact.id === asked.value?.id) ?? asked.value ?? {};
  if (!id || !name || version === undefined) return;
  const done = await run(props.client.id, () => api.POST("/api/clients/{client_id}/contacts/{contact_id}/archive",
    { params: { path: { client_id: props.client.id, contact_id: id } }, body: { version } }),
  (now) => !now.contacts.some((contact) => contact.id === id));
  if (!done) return;
  question.value?.close();
  emit("said", { title: t("client.wasArchived", { name }) });
  await nextTick(); // its row is gone
  document.getElementById("client-contacts-add")?.focus();
}

/** Also "Undo": the mark goes back to the contact that had it. */
async function makeMain(id: string): Promise<void> {
  const contact = props.client.contacts.find((one) => one.id === id);
  const before = props.client.contacts.find((one) => one.is_main);
  if (!contact) {
    mainProblem.value = t("client.changedMeanwhile");
    return;
  }
  const done = await runMain(props.client.id, () => api.POST("/api/clients/{client_id}/contacts/{contact_id}/main",
    { params: { path: { client_id: props.client.id, contact_id: id } }, body: { version: contact.version, main_seen: before?.id ?? null } }),
  (now) => now.contacts.some((one) => one.id === id && one.is_main));
  if (!done) return;
  emit("said", { title: t("client.isMain", { name: contact.name }), undo: before && before.id !== id ? before.id : undefined });
  document.getElementById(`edit-${id}`)?.focus(); // the pressed button is gone
}

defineExpose({ makeMain });
</script>

<template>
  <section
    class="mt-5 rounded-xl border border-border bg-surface p-4"
    aria-labelledby="client-contacts"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <h3
        id="client-contacts"
        class="font-bold text-ink-strong"
      >
        {{ t("client.contacts") }}
      </h3>
      <button
        v-if="mayChange"
        id="client-contacts-add"
        type="button"
        :class="ROW_BUTTON"
        @click="form?.open()"
      >
        {{ t("client.addContact") }}
      </button>
    </div>
    <NotSaved
      v-if="mainProblem"
      class="mb-4"
      :title="t('client.notSaved')"
      :text="mainProblem"
    />
    <p
      v-if="client.contacts.length === 0"
      class="text-ink-muted"
    >
      {{ t("client.noContacts") }}
    </p>
    <ul v-else>
      <li
        v-for="contact in client.contacts"
        :key="contact.id"
        :class="['grid gap-x-4 gap-y-2 border-t border-border py-3', columns]"
      >
        <span class="min-w-0 break-words">
          <bdi class="font-semibold text-ink-strong">{{ contact.name }}</bdi>
          <span
            v-if="contact.is_main"
            class="ml-2 whitespace-nowrap rounded-full bg-fv-area-teal-bg px-2 py-0.5 text-xs font-semibold text-fv-area-teal-ink"
          >{{ t("client.mainContact") }}</span>
          <span
            v-if="contact.job_title"
            class="block text-sm text-ink-muted"
          >{{ contact.job_title }}</span>
          <SaveButton
            v-if="mayChange && !contact.is_main"
            link
            class="mt-1 block text-sm"
            :aria-label="t('client.makeMainOf', { name: contact.name })"
            :disabled="mainBusy"
            @click="makeMain(contact.id)"
          >
            {{ t("client.makeMain") }}
          </SaveButton>
        </span>
        <span><span class="text-sm text-ink-muted">{{ t("client.phone") }}:</span> <bdi>{{ contact.phone ?? t("client.none") }}</bdi></span>
        <span class="min-w-0 break-words"><span class="text-sm text-ink-muted">{{ t("client.email") }}:</span> {{ contact.email ?? t("client.none") }}</span>
        <span
          v-if="severalSites"
          class="min-w-0 break-words"
        ><span class="text-sm text-ink-muted">{{ t("client.site") }}:</span> <bdi>{{ contact.site ?? t("client.allSites") }}</bdi></span>
        <span
          v-if="mayChange"
          class="flex items-start gap-2"
        >
          <button
            :id="`edit-${contact.id}`"
            type="button"
            :class="ROW_BUTTON"
            :aria-label="t('client.editRow', { name: contact.name })"
            @click="form?.open(contact.id)"
          >
            {{ t("client.editShort") }}
          </button>
          <button
            type="button"
            :class="ROW_BUTTON"
            :aria-label="t('client.archiveRow', { name: contact.name })"
            @click="ask(contact)"
          >
            {{ t("client.archiveShort") }}
          </button>
        </span>
      </li>
    </ul>
  </section>
  <ContactForm
    ref="form"
    :client="client"
    @changed="$emit('changed', $event)"
    @said="$emit('said', $event)"
  />
  <ArchiveQuestion
    ref="question"
    :name="asked?.name ?? ''"
    :text="client.name"
    :body="t(asked?.is_main ? 'client.archiveMainBody' : 'client.archiveContactBody')"
    :button="t('client.archiveContact')"
    :busy="busy"
    :problem="problem"
    @archive="archive"
  />
</template>
