<script setup lang="ts">
// The form to add or edit a contact.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import EditForm from "./EditForm.vue";
import type { FieldGroup, FormField, Said, Saved } from "./form";
import type { SavingOptions, Typed } from "./saving";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const form = ref<InstanceType<typeof EditForm> | null>(null);
const target = ref(""); // the contact in the form; a new one has an id that is not stored yet
const adding = ref(false);

const contactOf = (client: ClientPage) => client.contacts.find((contact) => contact.id === target.value);
const mainOf = (client: ClientPage) => client.contacts.find((contact) => contact.is_main);
const text = computed(() => (adding.value ? t("client.addContactText") : `${contactOf(props.client)?.name ?? ""} · ${props.client.name}`));

const saving: SavingOptions<Typed> = {
  fieldsOf,
  versionsOf: (client) => [contactOf(client)?.version ?? 0],
  send: (typed, from) => {
    const contact = contactOf(from);
    const { main, ...body } = typed as ReturnType<typeof fieldsOf>;
    const path = { client_id: from.id };
    return outcome(contact
      ? api.PUT("/api/clients/{client_id}/contacts/{contact_id}", { params: { path: { ...path, contact_id: contact.id } },
          body: { ...body, version: contact.version, make_main: main !== "" && !contact.is_main, main_seen: mainOf(from)?.id ?? null } })
      : api.POST("/api/clients/{client_id}/contacts", { params: { path }, body: { ...body, id: target.value } }), t("client.contactNameNeeded"));
  },
  read: (from) => outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: from.id } } })),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("client.archivedMeanwhile") : contactOf(client) ? "" : t("client.contactArchivedMeanwhile")),
};

function fieldsOf(client: ClientPage) {
  const contact = contactOf(client);
  return { name: contact?.name ?? "", phone: contact?.phone ?? "", job_title: contact?.job_title ?? "", email: contact?.email ?? "",
    site_id: contact?.site_id ?? "", main: contact?.is_main ? "yes" : "" };
}

function groups(client: ClientPage): FieldGroup[] {
  const contact = contactOf(client);
  const fields: FormField[] = [
    { key: "name", label: t("client.name"), max: 255, required: true },
    { key: "phone", label: t("client.phone"), max: 50, required: true },
    { key: "job_title", label: t("client.jobTitle"), max: 255 },
    { key: "email", label: t("client.email"), max: 255 },
  ];
  // The site of a contact may be archived: it stays until someone chooses another.
  const archived = contact?.site_id && !client.sites.some((site) => site.id === contact.site_id)
    ? [{ value: contact.site_id, label: t("client.archivedSite", { name: contact.site ?? "" }) }] : [];
  if (client.sites.length > 1 || archived.length > 0) {
    fields.push({ key: "site_id", label: t("client.site"), kind: "select", wide: true, options: [
      { value: "", label: t("client.allSites") }, ...client.sites.map((site) => ({ value: site.id, label: site.name })), ...archived,
    ] });
  }
  if (contact && !contact.is_main) {
    const main = mainOf(client);
    fields.push({ key: "main", label: t("client.mainContact"), kind: "check", wide: true,
      hint: main ? t("client.stopsBeingMain", { name: main.name }) : undefined });
  }
  return [{ fields }];
}

/** Without a contact: add one. */
function open(contactId?: string): void {
  adding.value = !contactId;
  target.value = contactId ?? crypto.randomUUID();
  void form.value?.open();
}

function saved({ name, replaced }: Saved): void {
  emit("said", { title: t(adding.value ? "client.wasAdded" : "client.wasSaved", { name }),
    text: replaced ? t("client.replaced", { name: replaced }) : undefined });
}

defineExpose({ open });
</script>

<template>
  <EditForm
    ref="form"
    name="contact-form"
    :client="client"
    :title="t(adding ? 'client.addContact' : 'client.editContact')"
    :text="text"
    :save-text="t(adding ? 'client.addContact' : 'client.save')"
    :groups="groups"
    :saving="saving"
    @saved="saved"
  />
</template>
