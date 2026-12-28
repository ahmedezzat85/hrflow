<script setup lang="ts">
// The sites of a client, shown only when it has more than one, and their changes.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import NotSaved from "@/shared/conflict/NotSaved.vue";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import { useArchiving } from "./archiving";
import type { ClientPage } from "./client";
import type { Said } from "./form";
import SiteForm from "./SiteForm.vue";
import { zoneName } from "./zones";

type Site = ClientPage["sites"][number];

const props = defineProps<{ client: ClientPage; mayChange: boolean }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const ROW_BUTTON = "btn btn-outline btn-row";

const severalSites = computed(() => props.client.sites.length > 1);
const linesAt = (siteId: string) => props.client.products.filter((line) => line.site_id === siteId).length;
const counted = (count: number) => (count === 1 ? t("client.oneProduct") : t("client.manyProducts", { count: String(count) }));
const archiveBody = computed(() => {
  const count = asked.value ? linesAt(asked.value.id) : 0;
  if (count === 0) return t("client.archiveSiteBody");
  return count === 1 ? t("client.archiveSiteOne") : t("client.archiveSiteMany", { count: String(count) });
});
const form = ref<InstanceType<typeof SiteForm> | null>(null);

const question = ref<InstanceType<typeof ArchiveQuestion> | null>(null);
const { asked, notice, busy, problem, ask, archive } = useArchiving<Site>({
  question,
  client: () => props.client,
  listOf: (client) => client.sites,
  send: (client, site) => api.POST("/api/clients/{client_id}/sites/{site_id}/archive",
    { params: { path: { client_id: client.id, site_id: site.id } }, body: { version: site.version } }),
  changed: (client) => emit("changed", client),
  archived: (name) => {
    emit("said", { title: t("client.wasArchived", { name }) });
    void nextTick(() => (document.getElementById("client-sites-add") ?? document.getElementById("client-add-site"))?.focus());
  },
});

defineExpose({ add: () => form.value?.open() });
</script>

<template>
  <NotSaved
    v-if="notice"
    class="mt-5"
    :title="t('client.notSaved')"
    :text="notice"
  />
  <section
    v-if="severalSites"
    class="mt-5 card p-4"
    aria-labelledby="client-sites"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <h3
        id="client-sites"
        class="card-title"
      >
        {{ t("client.sites") }}
      </h3>
      <button
        v-if="mayChange"
        id="client-sites-add"
        type="button"
        :class="ROW_BUTTON"
        @click="form?.open()"
      >
        {{ t("client.addSite") }}
      </button>
    </div>
    <ul>
      <li
        v-for="site in client.sites"
        :key="site.id"
        :class="['grid gap-x-4 gap-y-2 border-t border-fv-line py-3', mayChange ? 'md:grid-cols-[2fr_1fr_1fr_2fr_auto]' : 'md:grid-cols-4']"
      >
        <span class="min-w-0 break-words">
          <bdi class="block font-semibold text-ink-strong">{{ site.name }}</bdi>
          <span class="block text-sm text-ink-muted">{{ [site.city, site.address].filter(Boolean).join(" · ") }}</span>
        </span>
        <span><span class="text-sm text-ink-muted">{{ t("client.timeZone") }}:</span> {{ zoneName(site.time_zone) }}</span>
        <span><span class="text-sm text-ink-muted">{{ t("client.uses") }}:</span> {{ counted(linesAt(site.id)) }}</span>
        <span
          class="min-w-0 whitespace-pre-line break-words"
        ><template v-if="site.note"><span class="text-sm text-ink-muted">{{ t("client.note") }}:</span> {{ site.note }}</template></span>
        <span
          v-if="mayChange"
          class="flex items-start gap-2"
        >
          <button
            :id="`edit-${site.id}`"
            type="button"
            :class="ROW_BUTTON"
            :aria-label="t('client.editRow', { name: site.name })"
            @click="form?.open(site.id)"
          >
            {{ t("client.editShort") }}
          </button>
          <button
            type="button"
            :class="ROW_BUTTON"
            :aria-label="t('client.archiveRow', { name: site.name })"
            @click="ask(site)"
          >
            {{ t("client.archiveShort") }}
          </button>
        </span>
      </li>
    </ul>
  </section>
  <SiteForm
    ref="form"
    :client="client"
    @changed="$emit('changed', $event)"
    @said="$emit('said', $event)"
  />
  <ArchiveQuestion
    ref="question"
    :name="asked?.name ?? ''"
    :text="client.name"
    :body="archiveBody"
    :button="t('client.archiveSite')"
    :busy="busy"
    :problem="problem"
    @archive="archive"
  />
</template>
