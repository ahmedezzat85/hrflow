<script setup lang="ts">
// The sites of a client, shown only when it has more than one, and their changes.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import { useAction } from "./change";
import type { ClientPage } from "./client";
import type { Said } from "./form";
import SiteForm from "./SiteForm.vue";
import { zoneName } from "./zones";

type Site = ClientPage["sites"][number];

const props = defineProps<{ client: ClientPage; mayChange: boolean }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const ROW_BUTTON = "rounded-lg border border-field-outline bg-surface px-3 py-1.5 text-sm font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

const severalSites = computed(() => props.client.sites.length > 1);
const form = ref<InstanceType<typeof SiteForm> | null>(null);
const question = ref<InstanceType<typeof ArchiveQuestion> | null>(null);
const asked = ref<Site | null>(null);
const { busy, problem, run } = useAction((client) => emit("changed", client));

function ask(site: Site): void {
  asked.value = site;
  problem.value = "";
  void question.value?.open();
}

async function archive(): Promise<void> {
  const { id, name, version } = props.client.sites.find((site) => site.id === asked.value?.id) ?? asked.value ?? {};
  if (!id || !name || version === undefined) return;
  const done = await run(props.client.id, () => api.POST("/api/clients/{client_id}/sites/{site_id}/archive",
    { params: { path: { client_id: props.client.id, site_id: id } }, body: { version } }),
  (now) => !now.sites.some((site) => site.id === id));
  if (!done) return;
  question.value?.close();
  emit("said", { title: t("client.wasArchived", { name }) });
  await nextTick(); // its row is gone, and with one site left the whole list
  (document.getElementById("client-sites-add") ?? document.getElementById("client-add-site"))?.focus();
}

defineExpose({ add: () => form.value?.open() });
</script>

<template>
  <section
    v-if="severalSites"
    class="mt-5 rounded-xl border border-border bg-surface p-4"
    aria-labelledby="client-sites"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <h3
        id="client-sites"
        class="font-bold text-ink-strong"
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
        :class="['grid gap-x-4 gap-y-2 border-t border-border py-3', mayChange ? 'md:grid-cols-[2fr_1fr_2fr_auto]' : 'md:grid-cols-3']"
      >
        <span class="min-w-0 break-words">
          <bdi class="block font-semibold text-ink-strong">{{ site.name }}</bdi>
          <span class="block text-sm text-ink-muted">{{ [site.city, site.address].filter(Boolean).join(" · ") }}</span>
        </span>
        <span><span class="text-sm text-ink-muted">{{ t("client.timeZone") }}:</span> {{ zoneName(site.time_zone) }}</span>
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
    :body="t('client.archiveSiteBody')"
    :button="t('client.archiveSite')"
    :busy="busy"
    :problem="problem"
    @archive="archive"
  />
</template>
