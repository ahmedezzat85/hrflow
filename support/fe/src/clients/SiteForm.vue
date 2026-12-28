<script setup lang="ts">
// The form to add or edit a site.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import EditForm from "./EditForm.vue";
import type { FieldGroup, Said, Saved } from "./form";
import type { SavingOptions, Typed } from "./saving";
import { zoneOptions, type TimeZone } from "./zones";

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const form = ref<InstanceType<typeof EditForm> | null>(null);
const target = ref(""); // the site in the form; a new one has an id that is not stored yet
const adding = ref(false);
const only = ref<{ id: string; name: string } | null>(null); // the one site there was; the list is sorted by name
const zones = ref<TimeZone[]>([]);
const zonesFailed = ref(false);

const siteOf = (client: ClientPage) => client.sites.find((site) => site.id === target.value);
const text = computed(() => (adding.value ? props.client.name : `${siteOf(props.client)?.name ?? ""} · ${props.client.name}`));

const saving: SavingOptions<Typed> = {
  fieldsOf,
  versionsOf: (client) => [siteOf(client)?.version ?? 0],
  send: (typed, from) => {
    const site = siteOf(from);
    const body = typed as ReturnType<typeof fieldsOf>;
    const path = { client_id: from.id };
    return outcome(site
      ? api.PUT("/api/clients/{client_id}/sites/{site_id}", { params: { path: { ...path, site_id: site.id } }, body: { ...body, version: site.version } })
      : api.POST("/api/clients/{client_id}/sites", { params: { path }, body: { ...body, id: target.value } }), t("client.siteNameNeeded"));
  },
  read: (from) => outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: from.id } } })),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("client.archivedMeanwhile") : siteOf(client) ? "" : t("client.siteArchivedMeanwhile")),
};

function fieldsOf(client: ClientPage) {
  const site = siteOf(client);
  return { name: site?.name ?? "", city: site?.city ?? "", address: site?.address ?? "",
    time_zone: site?.time_zone ?? "Africa/Cairo", note: site?.note ?? "" };
}

function groups(client: ClientPage): FieldGroup[] {
  return [{ fields: [
    { key: "name", label: t("client.siteName"), max: 255, required: true },
    { key: "city", label: t("client.city"), max: 100 },
    { key: "address", label: t("client.address"), max: 500, wide: true },
    { key: "time_zone", label: t("client.timeZone"), kind: "select", required: true, wide: true,
      options: zoneOptions(zones.value, [fieldsOf(client).time_zone, ...client.sites.map((site) => site.time_zone)]),
      hint: zonesFailed.value ? t("client.zonesFailed") : undefined },
    { key: "note", label: t("client.note"), kind: "area", max: 2000, wide: true, hint: t("client.noPatients") },
  ] }];
}

async function loadZones(): Promise<void> {
  if (zones.value.length > 0) return;
  const answer = await api.GET("/api/time-zones").catch(() => null);
  zones.value = answer?.data ?? [];
  zonesFailed.value = zones.value.length === 0;
}

/** Without a site: add one. */
function open(siteId?: string): void {
  adding.value = !siteId;
  const [first, ...more] = props.client.sites;
  only.value = !siteId && first && more.length === 0 ? { id: first.id, name: first.name } : null;
  target.value = siteId ?? crypto.randomUUID();
  void loadZones();
  void form.value?.open();
}

function saved({ name, replaced }: Saved): void {
  const first = only.value && props.client.sites.find((site) => site.id === only.value?.id);
  if (adding.value) {
    emit("said", { title: t("client.wasAdded", { name }),
      text: props.client.sites.length === 2 && first ? t("client.nowTwoSites", { name: first.name }) : undefined });
  } else {
    emit("said", { title: t("client.wasSaved", { name }), text: replaced ? t("client.replaced", { name: replaced }) : undefined });
  }
}

defineExpose({ open });
</script>

<template>
  <EditForm
    ref="form"
    name="site-form"
    :client="client"
    :title="t(adding ? 'client.addSiteTitle' : 'client.editSite')"
    :text="text"
    :save-text="t(adding ? 'client.addSite' : 'client.save')"
    :groups="groups"
    :saving="saving"
    @saved="saved"
  >
    <p
      v-if="only"
      class="mb-5"
    >
      {{ t("client.secondSite", { name: only.name }) }}
    </p>
  </EditForm>
</template>
