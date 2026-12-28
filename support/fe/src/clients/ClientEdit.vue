<script setup lang="ts">
// The form with the details of a client.
import { ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import EditForm from "./EditForm.vue";
import type { FieldGroup } from "./form";
import type { SavingOptions, Typed } from "./saving";

defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage] }>();

// `max`: as long as the column (ClientDetails in be/app/clients/routes.py).
const GROUPS: FieldGroup[] = [
  { title: t("client.nameGroup"), fields: [
    { key: "name", label: t("client.name"), max: 255, required: true },
    { key: "name_ar", label: t("client.nameAr"), max: 255 },
    { key: "legal_name", label: t("client.legalName"), max: 255 },
    { key: "tax_number", label: t("client.taxNumber"), max: 50 },
  ] },
  { title: t("client.reachGroup"), fields: [
    { key: "address", label: t("client.address"), max: 500, wide: true },
    { key: "city", label: t("client.city"), max: 100 },
    { key: "phone", label: t("client.phone"), max: 50 },
  ] },
  { fields: [{ key: "note", label: t("client.staffNote"), kind: "area", max: 2000, wide: true, hint: t("client.noPatients") }] },
];

const form = ref<InstanceType<typeof EditForm> | null>(null);
const path = (client: ClientPage) => ({ params: { path: { client_id: client.id } } });
const saving: SavingOptions<Typed> = {
  fieldsOf: detailsOf,
  versionsOf: (client) => [client.version],
  send: (typed, from) => outcome(api.PUT("/api/clients/{client_id}", {
    ...path(from), body: { ...(typed as ReturnType<typeof detailsOf>), version: from.version } })),
  read: (from) => outcome(api.GET("/api/clients/{client_id}", path(from))),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("client.archivedMeanwhile") : ""),
};

function detailsOf(client: ClientPage) {
  const { name, name_ar, legal_name, tax_number, address, city, phone, note } = client;
  return { name, name_ar: name_ar ?? "", legal_name: legal_name ?? "", tax_number: tax_number ?? "",
    address: address ?? "", city: city ?? "", phone: phone ?? "", note: note ?? "" };
}

defineExpose({ open: () => form.value?.open() });
</script>

<template>
  <EditForm
    ref="form"
    name="client-edit"
    :client="client"
    :title="t('client.edit')"
    :text="t('client.editText')"
    :save-text="t('client.save')"
    :groups="() => GROUPS"
    :saving="saving"
  />
</template>
