<script setup lang="ts">
// The products a client uses (CLI-6): one line for each product and site. With several sites, one block for each.
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import { useArchiving } from "./archiving";
import type { ClientPage } from "./client";
import type { Said } from "./form";
import ProductLineForm from "./ProductLineForm.vue";
import { boughtText, dateText } from "./products";

type Line = ClientPage["products"][number] & { name: string };

const props = defineProps<{ client: ClientPage; mayChange: boolean }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const ROW_BUTTON = "btn btn-outline btn-row";
const CELL = "block min-w-0 py-1 break-words md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const HEAD = "table-head first:pl-4 last:pr-4";
const LABEL = "block text-xs font-semibold text-ink-muted md:hidden";

const severalSites = computed(() => props.client.sites.length > 1);
const lines = (client: ClientPage): Line[] => client.products.map((line) => ({ ...line, name: line.product_name }));
const blocks = computed(() => (severalSites.value
  ? props.client.sites.map((site) => ({ site: site.id, title: site.name, lines: lines(props.client).filter((l) => l.site_id === site.id) }))
  : [{ site: props.client.sites[0]?.id ?? "", title: t("client.products"), lines: lines(props.client) }]));

const form = ref<InstanceType<typeof ProductLineForm> | null>(null);
const question = ref<InstanceType<typeof ArchiveQuestion> | null>(null);
const addButton = (site: string) => `client-add-product-${site}`;
let askedAt = "";
const { asked, notice, busy, problem, ask, archive } = useArchiving<Line>({
  question,
  client: () => props.client,
  listOf: lines,
  send: (client, line) => api.POST("/api/clients/{client_id}/products/{line_id}/archive",
    { params: { path: { client_id: client.id, line_id: line.id } }, body: { version: line.version } }),
  changed: (client) => emit("changed", client),
  archived: (name) => {
    emit("said", { title: t("client.wasArchived", { name }) });
    void nextTick(() => document.getElementById(addButton(askedAt))?.focus());
  },
});

function askFor(line: Line): void {
  askedAt = line.site_id;
  ask(line);
}
</script>

<template>
  <NotSaved
    v-if="notice"
    class="mt-5"
    :title="t('client.notSaved')"
    :text="notice"
  />
  <h3
    v-if="severalSites"
    class="card-title mt-5"
  >
    {{ t("client.productsBySite") }}
  </h3>
  <section
    v-for="block in blocks"
    :key="block.site"
    :class="[severalSites ? 'mt-3' : 'mt-5', 'card p-4']"
    :aria-labelledby="`products-${block.site}`"
    data-testid="client-products"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <component
        :is="severalSites ? 'h4' : 'h3'"
        :id="`products-${block.site}`"
        class="card-title min-w-0 break-words font-head font-bold text-ink-strong"
      >
        <bdi>{{ block.title }}</bdi>
      </component>
      <button
        v-if="mayChange"
        :id="addButton(block.site)"
        type="button"
        :class="ROW_BUTTON"
        :aria-label="severalSites ? t('client.addProductAt', { name: block.title }) : undefined"
        @click="form?.open(block.site)"
      >
        {{ t("client.addProduct") }}
      </button>
    </div>
    <div
      v-if="block.lines.length === 0"
      class="py-6 text-center"
    >
      <span class="mb-2 inline-block text-ink-muted"><AppIcon name="box" /></span>
      <p class="font-semibold text-ink-strong">
        {{ t("client.noProducts") }}
      </p>
      <p class="text-ink-muted">
        {{ t("client.noProductsText") }}
      </p>
    </div>
    <table
      v-else
      role="table"
      :aria-labelledby="`products-${block.site}`"
      class="block w-full border-collapse md:table md:table-fixed"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr role="row">
          <th
            role="columnheader"
            scope="col"
            :class="HEAD"
          >
            {{ t("client.product") }}
          </th>
          <th
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-1/4']"
          >
            {{ t("client.boughtThrough") }}
          </th>
          <th
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-40']"
          >
            {{ t("client.installed") }}
          </th>
          <th
            v-if="mayChange"
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-44']"
          >
            <span class="sr-only">{{ t("client.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="line in block.lines"
          :key="line.id"
          role="row"
          class="block border-t border-fv-line py-3 md:table-row md:border-t-0 md:py-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold text-ink-strong']"
          >
            <bdi>{{ line.product_name }}</bdi>
            <span
              v-if="line.product_archived"
              class="block text-xs font-normal text-fv-area-ochre-ink"
            >{{ t("client.productArchived") }}</span>
          </th>
          <td
            role="cell"
            :class="[CELL, line.bought === 'not_set' ? 'text-ink-muted' : '']"
          >
            <span
              aria-hidden="true"
              :class="LABEL"
            >{{ t("client.boughtThrough") }}</span>
            <template v-if="line.distributor">
              <bdi>{{ line.distributor.name }}</bdi>
              <span
                v-if="line.distributor.archived"
                class="block text-xs text-ink-muted"
              >{{ t("client.archived") }}</span>
            </template>
            <template v-else>
              {{ boughtText(line.bought) }}
            </template>
          </td>
          <td
            role="cell"
            :class="[CELL, line.installed_on ? '' : 'text-ink-muted']"
          >
            <span
              aria-hidden="true"
              :class="LABEL"
            >{{ t("client.installed") }}</span>
            {{ line.installed_on ? dateText(line.installed_on) : t("client.notSet") }}
          </td>
          <td
            v-if="mayChange"
            role="cell"
            :class="[CELL, 'max-md:pt-2 md:text-right']"
          >
            <span class="inline-flex gap-2">
              <button
                :id="`edit-${line.id}`"
                type="button"
                :class="ROW_BUTTON"
                :aria-label="t('client.editRow', { name: line.product_name })"
                @click="form?.open(line.site_id, line.id)"
              >
                {{ t("client.editShort") }}
              </button>
              <button
                type="button"
                :class="ROW_BUTTON"
                :aria-label="t('client.archiveRow', { name: line.product_name })"
                @click="askFor(line)"
              >
                {{ t("client.archiveShort") }}
              </button>
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
  <ProductLineForm
    ref="form"
    :client="client"
    @changed="$emit('changed', $event)"
    @said="$emit('said', $event)"
  />
  <ArchiveQuestion
    ref="question"
    :title="t('client.archiveLineTitle')"
    :name="asked?.name ?? ''"
    :text="asked?.name ?? ''"
    :body="t('client.archiveLineBody')"
    :button="t('client.archiveLine')"
    :busy="busy"
    :problem="problem"
    @archive="archive"
  />
</template>
