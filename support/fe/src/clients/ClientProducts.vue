<script setup lang="ts">
// The products a client uses (CLI-6): one line for each product and site. With several sites, one block for each.
// Each line says its cover today (CON-3b).
import { computed, nextTick, ref } from "vue";

import { api } from "@/api/client";
import type { GraceCover } from "@/contracts/grace";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SystemsPanel from "@/systems/SystemsPanel.vue";

import ArchiveQuestion from "./ArchiveQuestion.vue";
import type { ReleaseButton } from "./ClientReleases.vue";
import { useArchiving } from "./archiving";
import type { ClientPage } from "./client";
import { coverGroup, type CoverFilter, type LineCover } from "./cover";
import CoverStatus from "./CoverStatus.vue";
import { dayAfter, type LineManage } from "./directCover";
import DirectCoverDialog from "./DirectCoverDialog.vue";
import type { Said } from "./form";
import { mayHaveFreeYear } from "./freeYear";
import FreeYearDialog from "./FreeYearDialog.vue";
import ProductLineForm from "./ProductLineForm.vue";
import { dateText } from "./products";

type Line = ClientPage["products"][number] & { name: string };

const props = defineProps<{
  client: ClientPage;
  mayChange: boolean;
  /** By line id; empty while it is read, or when it could not be. */
  cover: ReadonlyMap<string, LineCover>;
  reading: boolean;
  filter: CoverFilter;
  /** What a manager may do about cover, line by line (CON-13); null for everyone else. */
  manage: LineManage[] | null;
  /** By line id: the covers one decision of grace would take, for those that may get it today. */
  grace: ReadonlyMap<string, GraceCover[]>;
  /** "Start the free year" is for staff who may write contracts (CON-11). */
  mayStartFree: boolean;
  /** By contract number: early release of a line that waits on it (CON-5a). */
  release: ReadonlyMap<string, ReleaseButton>;
}>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said]; covered: []; stale: []; grace: [covers: GraceCover[]] }>();

const ROW_BUTTON = "btn btn-outline btn-row";
const CELL = "block min-w-0 py-1 break-words md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const HEAD = "table-head first:pl-4 last:pr-4";

interface Action { key: string; label: string; fill?: boolean; run: () => void }

const dialog = ref<InstanceType<typeof DirectCoverDialog> | null>(null);
const freeYear = ref<InstanceType<typeof FreeYearDialog> | null>(null);
const startable = (line: Line): boolean =>
  props.mayStartFree && !line.product_archived && mayHaveFreeYear(props.cover.get(line.id));
function startFree(line: Line): void {
  freeYear.value?.open({ lineId: line.id, version: line.version, installedOn: line.installed_on ?? null,
    clientName: props.client.name, productName: line.product_name,
    siteName: props.client.sites.find((site) => site.id === line.site_id)?.name ?? "" });
}
const manageOf = computed(() => new Map((props.manage ?? []).map((one) => [one.line_id, one])));
/** The buttons on a line's cover: answer a subscription, change or end what stands, or give cover where there is none. */
function actions(line: Line): Action[] {
  const due = props.grace.get(line.id);
  const grace: Action[] = due ? [{ key: "grace", label: t("grace.button"), run: () => emit("grace", due) }] : [];
  const found = manageOf.value.get(line.id);
  const waits = props.cover.get(line.id);
  const early = waits?.reason_code === "waits_release" ? props.release.get(waits.agreement_number ?? "") : undefined;
  const release: Action[] = early ? [{ key: "release", ...early }] : [];
  if (!found) return [...release, ...grace];
  const asked = { clientName: props.client.name, productName: line.product_name, today: found.today,
    siteName: props.client.sites.find((site) => site.id === line.site_id)?.name ?? "" };
  const stands = found.direct.map((cover): Action => ({
    key: cover.id,
    fill: cover.status === "to_confirm",
    label: cover.status === "to_confirm" ? t("direct.confirmOrRefuse")
      : found.direct.length > 1 ? t("direct.changeFrom", { date: dateText(cover.start_date) }) : t("direct.change"),
    run: () => dialog.value?.open({ ...asked, cover, kind: cover.kind as "cloud" | "free",
      others: found.direct.filter((one) => one.id !== cover.id),
      mode: cover.status === "to_confirm" ? "confirm" : "change", mayRefuse: true }),
  }));
  // New cover can be given where days are still free: none runs open-ended already, and the line is not covered, is on
  // grace, or has direct cover whose days end or have not begun. The server has the last word.
  const cover = props.cover.get(line.id);
  const taken = found.direct.some((one) => one.status === "to_confirm" || (!one.end_date && one.start_date <= found.today));
  const free = found.direct.length > 0 || (cover?.result === "covered" && cover.kind === "grace")
    || (cover?.result === "not_covered" && cover.reason_code !== "waits_release" && cover.reason_code !== "waits_manager");
  if (taken || !free) return [...release, ...grace, ...stands];
  const running = found.direct.find((one) => one.start_date <= found.today && one.end_date);
  const from = running?.end_date ? dayAfter(running.end_date) : undefined;
  const kind = found.in_subscription ? "cloud" as const : "free" as const;
  return [...release, ...grace, ...stands, { key: "give", label: t(kind === "cloud" ? "direct.setCloud" : "direct.giveFree"),
    run: () => dialog.value?.open({ ...asked, kind, mode: "give",
      line: { id: line.id, version: line.version, today: found.today, from } }) }];
}
const decidedElsewhere = (line: Line): boolean => !props.manage && props.cover.get(line.id)?.result === "to_confirm";
/** Whether the last column has anything to show. */
const hasActions = computed(() => props.mayChange || !!props.manage || props.release.size > 0
  || props.client.products.some((line) => startable({ ...line, name: line.product_name }))
  || [...props.cover.values()].some((cover) => cover.result === "to_confirm"));

/** The free year may have saved the installation date on the line, so the client is read again too. */
function freeStarted(said: Said): void {
  emit("said", said);
  emit("stale");
}

function covered(said: Said): void {
  emit("said", said);
  emit("covered");
}

const severalSites = computed(() => props.client.sites.length > 1);
const lines = (client: ClientPage): Line[] => client.products.map((line) => ({ ...line, name: line.product_name }));
const shown = computed(() => lines(props.client).filter((line) => {
  const cover = props.cover.get(line.id);
  return props.filter === "all" || (cover !== undefined && coverGroup(cover) === props.filter);
}));
const blocks = computed(() => (severalSites.value
  ? props.client.sites.map((site) => ({ site: site.id, title: site.name, lines: shown.value.filter((l) => l.site_id === site.id) }))
  : [{ site: props.client.sites[0]?.id ?? "", title: t("client.products"), lines: shown.value }])
  // A tab shows only the sites that have something to show.
  .filter((block) => props.filter === "all" || block.lines.length > 0));

/** "Bought through Atlas · installed 12 March 2024". */
function boughtLine(line: Line): string {
  const bought = line.distributor
    ? t("client.boughtThroughName", { name: line.distributor.name })
    : line.bought === "distributor" ? t("client.boughtADistributor") : line.bought === "direct" ? t("client.direct") : t("client.boughtNotSet");
  const by = line.distributor?.archived ? `${bought} (${t("client.archived")})` : bought;
  const installed = line.installed_on
    ? t("client.installedLine", { date: dateText(line.installed_on) })
    : t("client.installedNotSet");
  return `${by} · ${installed}`;
}

const form = ref<InstanceType<typeof ProductLineForm> | null>(null);

// What is installed at a site (SYS-2a), for people of Support, in both apps.
const session = useSession();
const maySeeSystems = computed(() => session.person?.permissions.has("desk.ticket.read") ?? false);
const systems = ref<InstanceType<typeof SystemsPanel> | null>(null);
const siteOf = (siteId: string) => props.client.sites.find((site) => site.id === siteId);
function openSystems(siteId: string): void {
  const site = siteOf(siteId);
  if (site) systems.value?.open({ id: site.id, name: site.name, city: site.city, clientId: props.client.id,
    clientName: props.client.name,
    archived: Boolean(props.client.archived_at) });
}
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
  <p
    v-if="blocks.length === 0 || (filter !== 'all' && shown.length === 0)"
    class="mt-5 card p-4 text-ink-muted"
  >
    {{ t("cover.nothingHere") }}
  </p>
  <section
    v-for="block in blocks"
    :key="block.site"
    :class="[severalSites ? 'mt-3' : 'mt-5', 'card p-4']"
    :aria-labelledby="`products-${block.site}`"
    data-testid="client-products"
  >
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <div class="flex min-w-0 items-center gap-2.5">
        <span
          v-if="severalSites"
          class="tile bg-fv-area-teal-bg text-fv-area-teal-ink"
        ><AppIcon name="clients" /></span>
        <component
          :is="severalSites ? 'h4' : 'h3'"
          :id="`products-${block.site}`"
          class="card-title min-w-0 break-words font-head font-bold text-ink-strong"
        >
          <button
            v-if="severalSites && maySeeSystems"
            type="button"
            class="link text-left font-bold"
            :title="t('systems.openLabel', { name: block.title })"
            @click="openSystems(block.site)"
          >
            <bdi>{{ block.title }}</bdi>
          </button>
          <bdi v-else>{{ block.title }}</bdi>
        </component>
        <!-- With one site the block is headed "Products it uses": the site's name stands beside it. -->
        <button
          v-if="!severalSites && maySeeSystems && siteOf(block.site)"
          type="button"
          class="link min-w-0 text-left wrap-anywhere"
          :aria-label="t('systems.openLabel', { name: siteOf(block.site)!.name })"
          @click="openSystems(block.site)"
        >
          <bdi>{{ siteOf(block.site)!.name }}</bdi>
        </button>
      </div>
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
            :class="[HEAD, 'md:w-2/5']"
          >
            {{ t("cover.today") }}
          </th>
          <th
            v-if="hasActions"
            role="columnheader"
            scope="col"
            :class="[HEAD, manage ? 'md:w-80' : 'md:w-44']"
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
            <span class="block text-sm font-normal text-ink-muted"><bdi>{{ boughtLine(line) }}</bdi></span>
            <span
              v-if="line.product_archived"
              class="block text-xs font-normal text-fv-area-ochre-ink"
            >{{ t("client.productArchived") }}</span>
          </th>
          <td
            role="cell"
            :class="CELL"
          >
            <CoverStatus
              v-if="cover.get(line.id)"
              :cover="cover.get(line.id)!"
            />
            <span
              v-else-if="reading"
              class="text-sm text-ink-muted"
            >{{ t("cover.reading") }}</span>
            <span
              v-else
              class="text-sm text-ink-muted"
            >{{ t("cover.failed") }}</span>
          </td>
          <td
            v-if="hasActions"
            role="cell"
            :class="[CELL, 'max-md:pt-2 md:text-right']"
          >
            <span class="inline-flex flex-wrap items-center gap-2 md:justify-end">
              <button
                v-if="startable(line)"
                type="button"
                class="btn btn-fill btn-row"
                :aria-label="t('direct.for', { action: t('freeYear.title'), product: line.product_name })"
                @click="startFree(line)"
              >
                {{ t("freeYear.title") }}
              </button>
              <button
                v-for="action in actions(line)"
                :key="action.key"
                type="button"
                :class="action.fill ? 'btn btn-fill btn-row' : ROW_BUTTON"
                :aria-label="t('direct.for', { action: action.label, product: line.product_name })"
                @click="action.run()"
              >
                {{ action.label }}
              </button>
              <span
                v-if="decidedElsewhere(line)"
                class="text-sm text-ink-muted"
              >{{ t("direct.managerDecides") }}</span>
              <template v-if="mayChange">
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
              </template>
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
  <DirectCoverDialog
    ref="dialog"
    @saved="covered"
    @stale="$emit('stale')"
  />
  <FreeYearDialog
    ref="freeYear"
    :may-save-date="mayChange"
    @saved="freeStarted"
    @stale="$emit('stale')"
  />
  <SystemsPanel
    v-if="maySeeSystems"
    ref="systems"
    @changed="$emit('stale')"
  />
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
