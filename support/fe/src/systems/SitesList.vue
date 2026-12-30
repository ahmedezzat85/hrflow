<script setup lang="ts">
// Every site with a recorded system (SYS-2b): its versions and its cover today, with the filters that answer "which
// sites run 8.0?" (SYS-5a). A site's name opens what is installed there.
import { computed, nextTick, onMounted, reactive, ref, useId, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { api } from "@/api/client";
import ClientInitials from "@/clients/ClientInitials.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import {
  chosen, coverShown, matching, NO_FILTERS, UNRECORDED,
  type Filters, type SiteList, type SiteRow,
} from "./sites";
import SystemsPanel from "./SystemsPanel.vue";

const id = useId();
const route = useRoute();
const router = useRouter();
const session = useSession();
const panel = ref<InstanceType<typeof SystemsPanel> | null>(null);
const data = ref<SiteList | null>(null);
const failed = ref(false);
const filters = reactive<Filters>({ ...NO_FILTERS });
let asked = 0;

const mayOpenClient = computed(() => session.person?.permissions.has("contracts.client.read") ?? false);
const clientRoute = computed(() => (router.hasRoute("contracts-client") ? "contracts-client" : "desk-client"));

async function read(blank: boolean): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  if (blank) data.value = null;
  const answer = await api.GET("/api/desk/sites").catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  if (answer.data) {
    data.value = answer.data;
    // A product that is installed nowhere any more, also one a link named, filters nothing.
    if (filters.product && !answer.data.products.some((one) => one.id === filters.product)) productChosen("");
  }
  else if (blank) failed.value = true;
}
onMounted(() => void read(true));

// A link from a version's "3 sites" names the product and the version.
watch(() => [route.query.product, route.query.release], ([product, release]) => {
  if (typeof product !== "string") return;
  Object.assign(filters, NO_FILTERS, { product, release: typeof release === "string" ? release : "" });
}, { immediate: true });

const product = computed(() => data.value?.products.find((one) => one.id === filters.product));
const release = (releaseId: string | null) => product.value?.releases.find((one) => one.id === releaseId);
function productChosen(value: string): void {
  filters.product = value;
  filters.release = "";
}

const productOptions = computed(() => [
  { value: "", label: t("siteList.anyProduct") },
  ...(data.value?.products ?? []).map((one) => ({ value: one.id, label: one.name })),
]);
const releaseOptions = computed(() => [
  { value: "", label: t("siteList.anyVersion") },
  ...(product.value?.releases ?? []).map((one) => ({
    value: one.id,
    label: one.state === "normal" ? one.number
      : t("siteList.versionNumber", { number: one.number, state: t(`versions.state.${one.state}`) }),
  })),
  { value: UNRECORDED, label: t("systems.notRecorded") },
]);
const coverOptions = computed(() => [
  { value: "", label: t("siteList.anyCover") },
  { value: "covered", label: t("siteList.covered") },
  { value: "partly", label: t("siteList.partly") },
  { value: "none", label: t("siteList.notCovered") },
]);

const all = computed(() => data.value?.sites ?? []);
const rows = computed(() => matching(all.value, filters));
const tabs = computed(() => [
  { behind: false, label: t("siteList.all"), count: all.value.length },
  { behind: true, label: t("siteList.behind"), count: matching(all.value, { ...NO_FILTERS, behind: true }).length },
]);
const summary = computed(() => {
  if (rows.value.length < all.value.length) {
    return t("siteList.some", { shown: String(rows.value.length), total: String(all.value.length) });
  }
  const clients = new Set(all.value.map((site) => site.client_id)).size;
  const sites = all.value.length === 1 ? t("versions.oneSite") : t("versions.manySites", { count: String(all.value.length) });
  return t("siteList.count", { sites, clients: clients === 1 ? t("siteList.oneClient")
    : t("siteList.manyClients", { count: String(clients) }) });
});

interface Versions {
  label: string;
  detail: string;
  tone: "success" | "warning" | "info";
}

/** With no product chosen, one word for the whole site. */
function versions(site: SiteRow): Versions {
  const systems = chosen(site, filters);
  const behind = systems.filter((one) => one.behind);
  const many = systems.length === 1 ? t("siteList.oneSystem") : t("siteList.manySystems", { count: String(systems.length) });
  if (behind.length) {
    const names = behind.map((one) => {
      const listed = data.value?.products.find((each) => each.id === one.product_id);
      return `${listed?.name ?? ""} ${listed?.releases.find((each) => each.id === one.release_id)?.number ?? ""}`;
    });
    return { tone: "warning", label: t("siteList.someBehind", { behind: String(behind.length), count: String(systems.length) }),
      detail: [...new Set(names)].join(", ") };
  }
  if (systems.some((one) => one.behind === null)) return { tone: "info", label: t("systems.notRecorded"), detail: many };
  return { tone: "success", label: t("siteList.upToDate"), detail: many };
}

/** With a product chosen: each of its systems at the site, with what is wrong with its version. */
function each(site: SiteRow): (Versions & { number: string })[] {
  return chosen(site, filters).map((one) => {
    const found = release(one.release_id);
    if (!found) return { number: "", tone: "info", label: t("systems.notRecorded"), detail: "" };
    const detail = [
      found.state === "normal" ? "" : t(`versions.state.${found.state}`),
      found.state === "known_fault" && found.fixed_in ? t("siteList.fixes", { number: found.fixed_in }) : "",
    ].filter(Boolean).join(" · ");
    return { number: found.number, tone: one.behind ? "warning" : "success",
      label: t(one.behind ? "systems.behind" : "systems.current"), detail };
  });
}

const search = ref<HTMLInputElement | null>(null);
/** The button that had the focus may be gone with its row, or with "no site matches": the search box takes it. */
async function keepFocus(): Promise<void> {
  await nextTick();
  if (!document.activeElement || document.activeElement === document.body) search.value?.focus();
}
function clear(): void {
  Object.assign(filters, NO_FILTERS);
  void keepFocus();
}

const TONES = {
  success: { mark: "bg-success-soft text-success", word: "text-success", icon: "check" },
  warning: { mark: "bg-warning-soft text-warning", word: "text-warning", icon: "clock" },
  danger: { mark: "bg-danger-soft text-danger", word: "text-danger", icon: "close" },
  info: { mark: "bg-info-soft text-ink-muted", word: "text-ink-label", icon: "info" },
} as const;

function open(site: SiteRow): void {
  panel.value?.open({ id: site.id, name: site.name, clientId: site.client_id, clientName: site.client_name, city: site.city ?? site.client_city,
    archived: false });
}
</script>

<template>
  <div data-testid="site-list">
    <ErrorState
      v-if="failed"
      @retry="read(true)"
    />
    <LoadingState v-else-if="!data" />
    <EmptyState
      v-else-if="!all.length"
      :title="t('siteList.emptyTitle')"
      :text="t('siteList.emptyText')"
    />
    <template v-else>
      <div
        role="group"
        :aria-label="t('siteList.show')"
        class="flex w-fit flex-wrap gap-1 card p-1"
      >
        <button
          v-for="tab in tabs"
          :key="tab.label"
          type="button"
          :class="['btn btn-row', filters.behind === tab.behind ? 'bg-brand-wash text-brand-ink' : 'btn-quiet']"
          :aria-pressed="filters.behind === tab.behind ? 'true' : 'false'"
          @click="filters.behind = tab.behind"
        >
          {{ tab.label }} <span class="font-bold">{{ tab.count }}</span>
        </button>
      </div>
      <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <input
          ref="search"
          v-model="filters.text"
          type="search"
          class="field w-full max-w-xs"
          :placeholder="t('siteList.search')"
          :aria-label="t('siteList.search')"
        >
        <div class="flex items-center gap-2">
          <label
            :for="`${id}-product`"
            class="text-sm text-ink-muted"
          >{{ t("siteList.product") }}</label>
          <SelectField
            :id="`${id}-product`"
            :model-value="filters.product"
            name="product"
            :options="productOptions"
            @update:model-value="productChosen(String($event))"
          />
        </div>
        <div
          v-if="product"
          class="flex items-center gap-2"
        >
          <label
            :for="`${id}-version`"
            class="text-sm text-ink-muted"
          >{{ t("siteList.version") }}</label>
          <SelectField
            :id="`${id}-version`"
            v-model="filters.release"
            name="version"
            :options="releaseOptions"
          />
        </div>
        <div class="flex items-center gap-2">
          <label
            :for="`${id}-cover`"
            class="text-sm text-ink-muted"
          >{{ t("siteList.cover") }}</label>
          <SelectField
            :id="`${id}-cover`"
            v-model="filters.cover"
            name="cover"
            :options="coverOptions"
          />
        </div>
      </div>
      <p
        class="mt-3 text-sm text-ink-muted"
        aria-live="polite"
        data-testid="site-count"
      >
        {{ summary }}
      </p>
      <EmptyState
        v-if="!rows.length"
        :title="t('siteList.noneTitle')"
        :text="t('siteList.noneText')"
      >
        <button
          type="button"
          class="btn btn-outline"
          @click="clear"
        >
          {{ t("siteList.clear") }}
        </button>
      </EmptyState>
      <section
        v-else
        class="mt-2 card overflow-hidden"
      >
        <table class="w-full text-left text-text">
          <thead class="max-md:sr-only">
            <tr class="border-b border-fv-line">
              <th class="table-head first:pl-4">
                {{ t("siteList.client") }}
              </th>
              <th class="table-head">
                {{ t("siteList.site") }}
              </th>
              <th class="table-head">
                {{ t("siteList.versions") }}
              </th>
              <th class="table-head">
                {{ t("siteList.coverToday") }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="site in rows"
              :key="site.id"
              class="border-b border-fv-line last:border-b-0 max-md:block max-md:py-2"
            >
              <td class="min-w-0 px-3 py-2.5 first:pl-4 max-md:block max-md:py-1">
                <span class="flex items-center gap-3">
                  <ClientInitials
                    :id="site.client_id"
                    :name="site.client_name"
                  />
                  <span class="min-w-0 wrap-anywhere">
                    <RouterLink
                      v-if="mayOpenClient"
                      :to="{ name: clientRoute, params: { id: site.client_id } }"
                      class="link block font-semibold"
                    ><bdi>{{ site.client_name }}</bdi></RouterLink>
                    <bdi
                      v-else
                      class="block font-semibold text-ink-strong"
                    >{{ site.client_name }}</bdi>
                    <bdi
                      v-if="site.city ?? site.client_city"
                      class="block text-sm text-ink-muted"
                    >{{ site.city ?? site.client_city }}</bdi>
                  </span>
                </span>
              </td>
              <td class="px-3 py-2.5 wrap-anywhere max-md:block max-md:py-1 max-md:pl-4">
                <button
                  type="button"
                  class="link font-bold"
                  @click="open(site)"
                >
                  <bdi>{{ site.name }}</bdi>
                </button>
              </td>
              <td class="px-3 py-2.5 max-md:block max-md:py-1 max-md:pl-4">
                <template v-if="filters.product">
                  <span
                    v-for="(one, at) in each(site)"
                    :key="at"
                    class="flex items-start gap-2.5"
                  >
                    <span class="min-w-10 font-bold text-ink-strong">{{ one.number }}</span>
                    <span :class="['mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', TONES[one.tone].mark]">
                      <AppIcon :name="TONES[one.tone].icon" />
                    </span>
                    <span class="min-w-0 wrap-anywhere">
                      <span :class="['block font-semibold', TONES[one.tone].word]">{{ one.label }}</span>
                      <span class="block text-sm text-ink-muted">{{ one.detail }}</span>
                    </span>
                  </span>
                </template>
                <span
                  v-else
                  class="flex items-start gap-2.5"
                >
                  <span :class="['mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', TONES[versions(site).tone].mark]">
                    <AppIcon :name="TONES[versions(site).tone].icon" />
                  </span>
                  <span class="min-w-0 wrap-anywhere">
                    <span :class="['block font-semibold', TONES[versions(site).tone].word]">{{ versions(site).label }}</span>
                    <bdi class="block text-sm text-ink-muted">{{ versions(site).detail }}</bdi>
                  </span>
                </span>
              </td>
              <td class="px-3 py-2.5 pr-4 max-md:block max-md:py-1 max-md:pl-4">
                <span class="flex items-start gap-2.5">
                  <span :class="['mt-0.5 grid size-5 shrink-0 place-items-center rounded-full', TONES[coverShown(site, filters).tone].mark]">
                    <AppIcon :name="coverShown(site, filters).icon" />
                  </span>
                  <span class="min-w-0 wrap-anywhere">
                    <span :class="['block font-semibold', TONES[coverShown(site, filters).tone].word]">{{ coverShown(site, filters).label }}</span>
                    <bdi class="block text-sm text-ink-muted">{{ coverShown(site, filters).detail }}</bdi>
                  </span>
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
    <SystemsPanel
      ref="panel"
      @changed="read(false)"
      @close="keepFocus"
    />
  </div>
</template>
