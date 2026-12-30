<script setup lang="ts">
// What is installed at one site, in a panel at the side (SYS-2a): each system with its version, its cover today, its
// last change and last check. People who do technical work add and name systems here; everyone else only reads.
import { computed, nextTick, ref, useId } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api } from "@/api/client";
import { longDate } from "@/clients/client";
import CoverStatus from "@/clients/CoverStatus.vue";
import { isDone, type PlaceTicket } from "@/desk/placeTickets";
import SiteTickets from "@/desk/SiteTickets.vue";
import SegmentedChoice from "@/desk/ticket/SegmentedChoice.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import AddSystemForm from "./AddSystemForm.vue";
import EditSystemForm from "./EditSystemForm.vue";
import HistoryView from "./HistoryView.vue";
import type { SiteOf, SiteSystems, System } from "./systems";

// `changed`: a system was saved; the client may have a new product.
const emit = defineEmits<{ changed: []; close: [] }>();

const id = useId();
const session = useSession();
const router = useRouter();
const dialog = ref<HTMLDialogElement | null>(null);
const site = ref<SiteOf | null>(null);
const data = ref<SiteSystems | null>(null);
const historyOf = ref(""); // the system whose history is shown in place of the list
const failed = ref(false);
const tab = ref<"systems" | "support" | "">("systems");
const tickets = ref<PlaceTicket[] | null>(null);
const ticketsFailed = ref(false);
const adding = ref<InstanceType<typeof AddSystemForm> | null>(null);
const editing = ref<InstanceType<typeof EditSystemForm> | null>(null);
let asked = 0;
let ticketsAsked = 0;

// An archived client is restored first.
const mayWrite = computed(() => !site.value?.archived && (session.person?.permissions.has("desk.ticket.write") ?? false));
// The contract page exists in the Contracts app only.
const contractPage = computed(() => router.hasRoute("contracts-contract"));
const inUse = computed(() => data.value?.systems.filter((one) => !one.no_longer_in_use_since) ?? []);
const versions = computed(() => {
  const known = inUse.value.filter((one) => one.behind !== null);
  const behind = known.filter((one) => one.behind).length;
  if (behind) return { text: t("systems.someBehind", { count: String(behind) }), tone: "text-warning" };
  if (!known.length || known.length < inUse.value.length) return { text: t("systems.notRecorded"), tone: "text-ink-label" };
  return { text: t("systems.upToDate"), tone: "text-success" };
});

const openTickets = computed(() => tickets.value?.filter((one) => !isDone(one)).length);
const tabs = computed(() => [
  { value: "systems" as const, label: `${t("placeTickets.systemsTab")} ${data.value ? inUse.value.length : ""}` },
  { value: "support" as const, label: `${t("placeTickets.supportTab")} ${tickets.value?.length ?? ""}` },
]);
// The client and the site go along as ids; "New ticket" is filled in from them.
const newTicket = computed(() => (mayWrite.value && site.value
  ? `/new?${new URLSearchParams({ client: site.value.clientId, site: site.value.id }).toString()}` : ""));

async function readTickets(): Promise<void> {
  const mine = ++ticketsAsked;
  const of = site.value;
  if (!of) return;
  ticketsFailed.value = false;
  tickets.value = null;
  const answer = await api.GET("/api/desk/sites/{site_id}/tickets", { params: { path: { site_id: of.id } } })
    .catch(() => ({ data: undefined }));
  if (mine !== ticketsAsked) return;
  tickets.value = answer.data?.tickets ?? null;
  ticketsFailed.value = !answer.data;
}

function lastLine(system: System): string {
  const change = system.last_change;
  return [
    change ? t("systems.lastChange", { date: longDate(change.on) }) : "",
    change?.by ?? "",
    system.last_checked ? t("systems.lastChecked", { date: longDate(system.last_checked) }) : "",
  ].filter(Boolean).join(" · ");
}

async function read(blank: boolean): Promise<void> {
  const mine = ++asked;
  const of = site.value;
  if (!of) return;
  failed.value = false;
  if (blank) data.value = null;
  const answer = await api.GET("/api/desk/sites/{site_id}/systems", { params: { path: { site_id: of.id } } })
    .catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  if (answer.data) data.value = answer.data;
  else if (blank) failed.value = true;
}

function open(of: SiteOf): void {
  site.value = of;
  historyOf.value = "";
  tab.value = "systems";
  dialog.value?.showModal();
  void read(true);
  void readTickets();
}

/** The "Edit" button of a system taken out of use goes away: the focus moves to "Add a system". */
async function retired(siteId: string, now: SiteSystems): Promise<void> {
  changed(siteId, now);
  await nextTick();
  document.getElementById(`${id}-add`)?.focus();
}

/** Back to the list, where the focus returns to the system's "History". */
async function back(): Promise<void> {
  const from = historyOf.value;
  historyOf.value = "";
  await nextTick();
  document.getElementById(`${id}-${from}-history`)?.focus();
}

/** `now`: the site as stored; without it the list is read again. */
function changed(siteId: string, now?: SiteSystems): void {
  emit("changed");
  if (siteId !== site.value?.id) return;
  if (!now) {
    void read(false);
    return;
  }
  asked++;
  data.value = now;
}

defineExpose({ open });
</script>

<template>
  <dialog
    ref="dialog"
    :aria-labelledby="`${id}-title`"
    class="m-0 ml-auto h-dvh max-h-none w-[44rem] max-w-full border-0 border-l border-fv-line bg-surface p-0 text-left
      text-text shadow-dialog backdrop:bg-fv-scrim"
    @close="asked++; ticketsAsked++; emit('close')"
    @click.self="dialog?.close()"
  >
    <!-- Nothing is drawn, and nothing counts as loading, until a site was opened. -->
    <div
      v-if="site"
      class="flex h-full flex-col"
      data-testid="systems-panel"
    >
      <div class="dialog-head">
        <span
          aria-hidden="true"
          class="tile tile-large bg-fv-area-teal-bg text-fv-area-teal-ink"
        >
          <AppIcon name="clients" />
        </span>
        <div class="min-w-0 grow wrap-anywhere">
          <h2
            :id="`${id}-title`"
            class="dialog-title"
          >
            <bdi>{{ site?.name }}</bdi>
          </h2>
          <p class="text-sm text-ink-muted">
            <bdi>{{ [site?.clientName, site?.city].filter(Boolean).join(" · ") }}</bdi>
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
        <HistoryView
          v-if="historyOf"
          :system-id="historyOf"
          :site="site"
          :may-write="mayWrite"
          @back="back"
          @changed="changed(site!.id)"
        />
        <ErrorState
          v-else-if="failed"
          @retry="read(true)"
        />
        <LoadingState v-else-if="!data" />
        <template v-else>
          <div class="mb-4 flex flex-wrap gap-2">
            <p
              v-if="inUse.length"
              class="card min-w-40 px-3 py-2"
              data-testid="versions-tile"
            >
              <span class="block text-sm text-ink-muted">{{ t("systems.versions") }}</span>
              <span :class="['font-semibold', versions.tone]">{{ versions.text }}</span>
            </p>
            <p
              v-if="tickets"
              class="card min-w-40 px-3 py-2"
              data-testid="open-tickets-tile"
            >
              <span class="block text-sm text-ink-muted">{{ t("placeTickets.openTile") }}</span>
              <span class="font-semibold text-ink-strong">{{ openTickets }}</span>
            </p>
          </div>
          <SegmentedChoice
            v-model="tab"
            class="mb-4"
            :label="t('placeTickets.tabs')"
            label-hidden
            :options="tabs"
          />
          <SiteTickets
            v-if="tab === 'support'"
            :tickets="tickets"
            :failed="ticketsFailed"
            :new-ticket="newTicket"
            @retry="readTickets"
          />
          <div
            v-if="tab === 'systems'"
            class="mb-3 flex flex-wrap items-center justify-between gap-2"
          >
            <h3 class="font-semibold text-ink-strong">
              {{ t("systems.heading") }}
            </h3>
            <SaveButton
              v-if="mayWrite"
              :id="`${id}-add`"
              primary
              @click="site && adding?.open(site)"
            >
              <AppIcon name="plus" />
              {{ t("systems.add") }}
            </SaveButton>
          </div>
          <div
            v-if="tab === 'systems' && !data.systems.length"
            class="card p-4"
          >
            <p class="font-semibold text-ink-strong">
              {{ t("systems.emptyTitle") }}
            </p>
            <p class="text-sm text-ink-muted">
              {{ t("systems.emptyText") }}
            </p>
          </div>
          <ul
            v-else-if="tab === 'systems'"
            class="grid gap-2"
          >
            <li
              v-for="system in data.systems"
              :key="system.id"
              :data-system="system.name ?? system.product_name"
              class="card grid gap-2 p-3 wrap-anywhere"
            >
              <p>
                <bdi class="font-semibold text-ink-strong">{{ system.product_name }}</bdi>
                <bdi
                  v-if="system.name"
                  class="block text-sm text-ink-muted"
                >{{ system.name }}</bdi>
              </p>
              <p
                v-if="system.no_longer_in_use_since"
                class="text-sm text-ink-muted"
              >
                {{ t("systems.goneSince", { date: longDate(system.no_longer_in_use_since) }) }}
              </p>
              <div
                v-else
                class="grid gap-3 sm:grid-cols-2"
              >
                <div>
                  <p class="text-sm text-ink-muted">
                    {{ t("systems.version") }}
                  </p>
                  <p
                    :id="`${id}-${system.id}-version`"
                    class="flex flex-wrap items-center gap-2"
                  >
                    <span class="font-semibold text-ink-strong">{{ system.number ?? t("systems.notRecorded") }}</span>
                    <span
                      v-if="system.behind !== null"
                      :class="['pill', system.behind ? 'bg-warning-soft text-warning' : 'bg-success-soft text-success']"
                    >{{ t(system.behind ? "systems.behind" : "systems.current") }}</span>
                    <span
                      v-if="system.release_state && system.release_state !== 'normal'"
                      :class="['pill', system.release_state === 'known_fault' ? 'bg-danger-soft text-danger'
                        : 'bg-info-soft text-ink-label']"
                    >{{ t(`versions.state.${system.release_state}`) }}</span>
                  </p>
                  <p
                    v-if="system.fault"
                    class="text-sm"
                  >
                    <bdi>{{ system.fault }}</bdi>
                  </p>
                </div>
                <div>
                  <p class="text-sm text-ink-muted">
                    {{ t("systems.cover") }}
                  </p>
                  <CoverStatus :cover="system.cover" />
                  <p
                    v-if="system.cover.agreement_id && system.cover.agreement_number"
                    class="text-sm"
                  >
                    <RouterLink
                      v-if="contractPage"
                      class="link"
                      :to="{ name: 'contracts-contract', params: { id: system.cover.agreement_id } }"
                    >
                      {{ system.cover.agreement_number }}
                    </RouterLink>
                    <span v-else>{{ system.cover.agreement_number }}</span>
                  </p>
                </div>
              </div>
              <div class="flex flex-wrap items-center justify-between gap-2 text-sm text-ink-muted">
                <span>{{ lastLine(system) }}</span>
                <button
                  :id="`${id}-${system.id}-history`"
                  type="button"
                  class="link ml-auto"
                  :aria-label="t('history.openLabel', { name: system.name ?? system.product_name })"
                  @click="historyOf = system.id"
                >
                  {{ t("history.open") }}
                </button>
                <SaveButton
                  v-if="mayWrite && !system.no_longer_in_use_since"
                  link
                  :aria-label="t('systems.editLabel', { name: system.name ?? system.product_name })"
                  :aria-describedby="`${id}-${system.id}-version`"
                  @click="site && editing?.open(site, system)"
                >
                  {{ t("systems.edit") }}
                </SaveButton>
              </div>
            </li>
          </ul>
        </template>
      </div>
    </div>
    <template v-if="mayWrite">
      <AddSystemForm
        ref="adding"
        :data="data"
        @changed="changed"
        @stale="read(false)"
      />
      <EditSystemForm
        ref="editing"
        @changed="changed"
        @retired="retired"
        @stale="read(false)"
      />
    </template>
  </dialog>
</template>
