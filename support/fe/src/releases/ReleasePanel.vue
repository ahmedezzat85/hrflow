<script setup lang="ts">
// The versions of one product, in a panel at the side (SYS-1): the highest number first, which is the current one.
// People who keep versions add, change and mark them here; everyone else who may see the panel only reads it.
import { computed, ref, useId } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api } from "@/api/client";
import { longDate } from "@/clients/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import ReleaseForm from "./ReleaseForm.vue";
import { STATE_CHIP, type ProductVersions, type Release } from "./releases";

const emit = defineEmits<{ changed: [] }>();

const id = useId();
const session = useSession();
const router = useRouter();
const dialog = ref<HTMLDialogElement | null>(null);
const name = ref("");
const productId = ref("");
const versions = ref<ProductVersions | null>(null);
const failed = ref(false);
const form = ref<InstanceType<typeof ReleaseForm> | null>(null);
let asked = 0;

const mayKeep = computed(() => session.person?.permissions.has("desk.release.manage") ?? false);

/** The list of sites filtered to one version (SYS-5a), for a person who may open it in this app. */
function sitesPage(release: Release) {
  const may = (key: string) => session.person?.permissions.has(key) ?? false;
  if (!may("desk.ticket.read")) return null;
  const query = { product: productId.value, release: release.id };
  if (router.hasRoute("desk-sites")) return { name: "desk-sites", query };
  return may("contracts.client.read") ? { name: "contracts-clients", query: { tab: "sites", ...query } } : null;
}

const sites = (count: number) => (count === 1 ? t("versions.oneSite") : t("versions.manySites", { count: String(count) }));
const installed = computed(() => {
  const now = versions.value;
  if (!now?.installed_sites) return "";
  return [
    t("versions.installedAt", { sites: sites(now.installed_sites) }),
    now.behind_sites ? t("versions.behindSites", { count: String(now.behind_sites) }) : "",
    now.unrecorded_sites ? t("versions.unrecorded", { sites: sites(now.unrecorded_sites) }) : "",
  ].filter(Boolean).join(" · ");
});
const fixOf = (release: Release) => versions.value?.releases.find((one) => one.id === release.fixed_in_id)?.number;
function detail(release: Release): string {
  const fix = fixOf(release);
  return [
    t("versions.released", { date: longDate(release.released_on) }),
    release.fault,
    fix ? t("versions.fixedInText", { number: fix }) : "",
  ].filter(Boolean).join(" · ");
}

async function load(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  const { data } = await api.GET("/api/desk/products/{product_id}/releases",
    { params: { path: { product_id: productId.value } } }).catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  if (data) versions.value = data;
  else failed.value = true;
}

function open(product: { id: string; name: string }): void {
  productId.value = product.id;
  name.value = product.name;
  versions.value = null;
  dialog.value?.showModal();
  void load();
}

/** Reads the list again without blanking it. */
async function reload(): Promise<void> {
  const mine = ++asked;
  const { data } = await api.GET("/api/desk/products/{product_id}/releases",
    { params: { path: { product_id: productId.value } } }).catch(() => ({ data: undefined }));
  if (mine === asked && data) versions.value = data;
}

function changed(now: ProductVersions): void {
  asked++;
  if (now.id === productId.value) versions.value = now;
  emit("changed");
}

defineExpose({ open });
</script>

<template>
  <dialog
    ref="dialog"
    :aria-labelledby="`${id}-title`"
    class="m-0 ml-auto h-dvh max-h-none w-[36rem] max-w-full border-0 border-l border-fv-line bg-surface p-0 text-left
      text-text shadow-dialog backdrop:bg-fv-scrim"
    @close="asked++"
    @click.self="dialog?.close()"
  >
    <div
      class="flex h-full flex-col"
      data-testid="release-panel"
    >
      <div class="dialog-head">
        <span
          aria-hidden="true"
          class="tile tile-large bg-fv-area-blue-bg text-fv-area-blue-ink"
        >
          <AppIcon name="box" />
        </span>
        <div class="min-w-0 grow wrap-anywhere">
          <h2
            :id="`${id}-title`"
            class="dialog-title"
          >
            <bdi>{{ name }}</bdi>
          </h2>
          <p
            v-if="installed"
            class="text-sm text-ink-muted"
            data-testid="installed"
          >
            {{ installed }}
          </p>
        </div>
        <button
          type="button"
          class="btn-icon"
          :aria-label="t('clientSearch.close')"
          @click="dialog?.close()"
        >
          <AppIcon name="close" />
        </button>
      </div>

      <div class="dialog-body min-h-0 grow overflow-y-auto">
        <ErrorState
          v-if="failed"
          @retry="load"
        />
        <LoadingState v-else-if="!versions" />
        <template v-else>
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 class="font-semibold text-ink-strong">
              {{ t("versions.heading") }}
            </h3>
            <SaveButton
              v-if="mayKeep && versions.can_add"
              primary
              @click="form?.open(versions)"
            >
              <AppIcon name="plus" />
              {{ t("versions.add") }}
            </SaveButton>
          </div>
          <p
            v-if="mayKeep && !versions.can_add"
            class="mb-3 text-sm text-ink-muted"
          >
            {{ t("versions.cannotAddHere") }}
          </p>
          <div
            v-if="!versions.releases.length"
            class="card p-4"
          >
            <p class="font-semibold text-ink-strong">
              {{ t("versions.emptyTitle") }}
            </p>
            <p class="text-sm text-ink-muted">
              {{ t("versions.emptyText") }}
            </p>
          </div>
          <template v-else>
            <ul class="grid gap-2">
              <li
                v-for="release in versions.releases"
                :key="release.id"
                :data-release="release.number"
                class="card flex items-start gap-3 p-3"
              >
                <div class="min-w-0 grow wrap-anywhere">
                  <p class="flex flex-wrap items-center gap-2">
                    <span class="text-lg font-semibold text-ink-strong">{{ release.number }}</span>
                    <span
                      v-if="release.current"
                      :class="['pill', STATE_CHIP.current]"
                    >{{ t("versions.current") }}</span>
                    <span
                      v-if="release.state !== 'normal'"
                      :class="['pill', STATE_CHIP[release.state]]"
                    >{{ t(`versions.state.${release.state}`) }}</span>
                  </p>
                  <p class="text-sm text-ink-muted">
                    <bdi>{{ detail(release) }}</bdi>
                  </p>
                  <p
                    v-if="release.note"
                    class="text-sm whitespace-pre-line"
                  >
                    <bdi>{{ release.note }}</bdi>
                  </p>
                </div>
                <template v-if="release.sites">
                  <RouterLink
                    v-if="sitesPage(release)"
                    :to="sitesPage(release)!"
                    class="link text-sm whitespace-nowrap"
                    :aria-label="t('versions.sitesLabel', { sites: sites(release.sites), number: release.number })"
                  >
                    {{ sites(release.sites) }}
                  </RouterLink>
                  <span
                    v-else
                    class="text-sm whitespace-nowrap text-ink-muted"
                  >{{ sites(release.sites) }}</span>
                </template>
                <SaveButton
                  v-if="mayKeep"
                  row
                  :aria-label="t('versions.changeLabel', { number: release.number })"
                  @click="form?.open(versions, release)"
                >
                  {{ t("versions.change") }}
                </SaveButton>
              </li>
            </ul>
            <p class="mt-3 text-sm text-ink-muted">
              {{ t("versions.footnote") }}
            </p>
          </template>
        </template>
      </div>
    </div>
    <ReleaseForm
      v-if="mayKeep"
      ref="form"
      @changed="changed"
      @stale="reload"
    />
  </dialog>
</template>
