<script setup lang="ts">
// The list of tickets (TKT-3): six tabs with counts, search, a priority filter and one row for each ticket. An open
// list reads itself again, without counting as something the person did. Keys: ↑ ↓ move between tickets, Enter opens
// one (it is a link), / goes to the search box, A assigns the ticket the keyboard is on; N is Support Desk's own (NewTicketKey.vue).
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { api, BACKGROUND } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import ListToolbar, { type Pill as Tabbed } from "@/shared/ListToolbar.vue";
import { initials } from "@/shared/nav";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import AssignDialog from "../ticket/AssignDialog.vue";
import { rememberList } from "../ticket/list";
import { shortNumber } from "../ticket/number";
import {
  COLUMNS, coverPill, duePill, PRIORITIES, paidPill, priorityPill, startPill, statusPill, TABS,
  type Priority, type Sort, type Tab, type TicketQueue,
} from "./queue";

const WAIT_MS = 250;
const filterId = useId();
// The dot the drawing puts in front of the word in a pill; a narrower screen keeps the room for the words.
const DOT = "xl:before:mr-1.5 xl:before:inline-block xl:before:size-1.5 xl:before:rounded-full xl:before:bg-current xl:before:align-middle";
const REFRESH_MS = 30_000;

const route = useRoute();
const router = useRouter();
const session = useSession();
const mayOpen = computed(() => session.person?.permissions.has("desk.ticket.write") ?? false);

// The tab, the filter, the sort and the page are in the address, so that Back from a ticket returns to them. The
// typed search is not: it can name a person.
const one = <V extends string>(value: unknown, allowed: readonly V[]): V | null =>
  allowed.find((each) => each === value) ?? null;
const tab = computed<Tab>(() => one(route.query.tab, TABS) ?? "open");
const priority = computed<Priority | null>(() => one(route.query.priority, PRIORITIES));
const sort = computed<Sort | null>(() => one(route.query.sort, COLUMNS));
const descending = computed(() => route.query.dir === "desc");
const page = computed(() => Math.max(1, Math.floor(Number(route.query.page)) || 1));

function go(changed: Record<string, string | undefined>): void {
  void router.replace({ query: { ...route.query, page: undefined, ...changed } });
}

const text = ref("");
const listed = ref<TicketQueue | null>(null);
const failed = ref(false);
const now = ref(Date.now());
const body = ref<HTMLElement | null>(null);
const toolbar = ref<{ focusSearch: () => void } | null>(null);
let asked = 0;
let waiting: ReturnType<typeof setTimeout> | undefined;
let refresh: ReturnType<typeof setInterval> | undefined;

// "Assign" from the list: the A key on a ticket, and a button where nobody has it in the Unassigned tab.
const assigning = ref("");
const assignDialog = ref<InstanceType<typeof AssignDialog> | null>(null);
const mayAssign = computed(() => mayOpen.value && tab.value !== "done");
async function assign(id: string): Promise<void> {
  assigning.value = id;
  await nextTick();
  await assignDialog.value?.open();
}

// "Previous" and "Next" on the ticket page walk the rows shown here.
const remember = (): void => rememberList(listed.value?.rows.map((row) => row.id) ?? [], t(`queue.tabs.${tab.value}`));

const links = (): HTMLAnchorElement[] => [...(body.value?.querySelectorAll<HTMLAnchorElement>("a[data-ticket]") ?? [])];

/** `quiet`: the list reading itself again. It keeps what is shown when it fails. */
async function load(quiet = false): Promise<void> {
  const mine = ++asked;
  if (!quiet) failed.value = false;
  const answer = await api.POST("/api/desk/tickets/search", {
    body: {
      tab: tab.value, text: text.value, priority: priority.value, sort: sort.value, descending: descending.value,
      page: page.value,
    },
    headers: quiet ? BACKGROUND : {},
  }).catch(() => ({ data: undefined }));
  if (mine !== asked) return; // an older answer, arriving late
  if (!answer.data) {
    if (!quiet) failed.value = true;
    return;
  }
  // Rows that change places lose the focus: the ticket that had it gets it back.
  const held = links().find((link) => link === document.activeElement)?.dataset.ticket;
  listed.value = answer.data;
  failed.value = false;
  now.value = Date.now();
  if (!held) return;
  await nextTick();
  links().find((link) => link.dataset.ticket === held)?.focus();
}

const again = (): void => {
  if (document.visibilityState === "visible") void load(true);
};

watch([tab, priority, sort, descending, page], () => {
  if (route.name === "desk-home") void load();
});
watch(text, () => {
  clearTimeout(waiting);
  waiting = setTimeout(() => {
    if (page.value > 1) go({});
    else void load();
  }, WAIT_MS);
});

function onKey(event: KeyboardEvent): void {
  if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented || document.querySelector("dialog[open]")) return;
  const at = event.target instanceof HTMLElement ? event.target : null;
  if (event.key === "/") {
    if (at?.closest("input, textarea, select, [contenteditable]")) return;
    event.preventDefault();
    toolbar.value?.focusSearch();
    return;
  }
  if (event.code === "KeyA" && !event.shiftKey && !event.repeat) {
    const id = at?.closest<HTMLElement>("tr")?.querySelector<HTMLElement>("a[data-ticket]")?.dataset.ticket;
    if (!id || !mayAssign.value || !body.value?.contains(at)) return;
    event.preventDefault();
    void assign(id);
    return;
  }
  if ((event.key !== "ArrowDown" && event.key !== "ArrowUp") || event.shiftKey) return;
  // From the page itself, the search box or a row; anywhere else the arrows keep their own meaning.
  if (at && at !== document.body && !at.matches("[data-list-search]") && !body.value?.contains(at)) return;
  const all = links();
  if (!all.length) return;
  event.preventDefault();
  const from = all.findIndex((link) => link === document.activeElement);
  const step = event.key === "ArrowDown" ? 1 : -1;
  all[from < 0 ? 0 : Math.max(0, Math.min(all.length - 1, from + step))]?.focus();
}

onMounted(() => {
  document.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", again);
  refresh = setInterval(again, REFRESH_MS);
  void load();
});
onBeforeUnmount(() => {
  asked += 1;
  clearTimeout(waiting);
  clearInterval(refresh);
  document.removeEventListener("keydown", onKey);
  document.removeEventListener("visibilitychange", again);
});

const tabs = computed<Tabbed<Tab>[]>(() => TABS.map((value) => ({
  value,
  label: t(`queue.tabs.${value}`),
  count: listed.value?.counts[value] ?? 0,
  tone: value === "unassigned" ? "warning" : value === "waiting" ? "info" : value === "overdue" ? "danger" : undefined,
})));
const priorities = computed(() => [
  { value: "", label: t("queue.anyPriority") },
  ...PRIORITIES.map((value) => ({ value: value as string, label: t(`ticket.priorities.${value}`) })),
]);

// The column the rows are in order of: without a choice, the next deadline.
const shownSort = computed<Sort>(() => sort.value ?? "due");
function sortBy(column: Sort): void {
  const turned = column === shownSort.value && !descending.value;
  go({ sort: column, dir: turned ? "desc" : undefined });
}

const WIDTHS: Record<Sort, string> = {
  number: "w-24 xl:w-26", title: "", status: "w-31 xl:w-35", priority: "w-20 xl:w-26", owner: "w-16 xl:w-27",
  cover: "w-26 xl:w-31", start: "w-19 xl:w-23", due: "w-28 xl:w-34",
};

const summary = computed(() => {
  const { total = 0, rows = [], page: at = 1, page_size: size = 1 } = listed.value ?? {};
  const first = total ? (at - 1) * size + 1 : 0;
  return {
    shown: t(total === 1 ? "queue.shownOne" : "queue.shown",
      { from: String(first), to: String(first + rows.length - (total ? 1 : 0)), count: String(total) }),
    pages: Math.max(1, Math.ceil(total / size)),
    at,
  };
});

/** A click anywhere in a row is a click on its link, for the mouse; the keyboard has the link itself. */
function openRow(event: MouseEvent, id: string): void {
  const at = event.target instanceof Element ? event.target : null;
  if (at?.closest("a, button") || window.getSelection()?.toString()) return;
  remember();
  void router.push({ name: "desk-ticket", params: { id } });
}

const nothing = computed(() => listed.value !== null && listed.value.counts.open + listed.value.counts.done === 0
  && !text.value.trim() && !priority.value);
function clear(): void {
  text.value = "";
  go({ priority: undefined });
}
</script>

<template>
  <div data-testid="ticket-queue">
    <ErrorState
      v-if="failed"
      @retry="load()"
    />
    <LoadingState v-else-if="!listed" />
    <EmptyState
      v-else-if="nothing"
      :title="t('queue.emptyTitle')"
      :text="t('queue.emptyText')"
    >
      <RouterLink
        v-if="mayOpen"
        class="btn btn-fill"
        :to="{ name: 'desk-new' }"
      >
        <AppIcon name="plus" />{{ t("queue.newTicket") }}
      </RouterLink>
    </EmptyState>
    <template v-else>
      <AssignDialog
        v-if="assigning"
        ref="assignDialog"
        :key="assigning"
        :ticket-id="assigning"
        @assigned="load(true)"
        @changed="load(true)"
      />
      <ListToolbar
        ref="toolbar"
        v-model:search="text"
        :chosen="tab"
        :pills="tabs"
        :pills-label="t('queue.show')"
        :search-label="t('queue.search')"
        @update:chosen="go({ tab: $event, sort: undefined, dir: undefined })"
      >
        <template #filters>
          <div class="w-40 max-md:w-full">
            <label
              class="sr-only"
              :for="filterId"
            >{{ t("queue.priorityFilter") }}</label>
            <SelectField
              :id="filterId"
              :model-value="priority ?? ''"
              :options="priorities"
              name="priority"
              @update:model-value="go({ priority: String($event) || undefined })"
            />
          </div>
        </template>
        <template #actions>
          <RouterLink
            v-if="mayOpen"
            class="btn btn-fill max-md:w-full"
            :to="{ name: 'desk-new' }"
          >
            {{ t("queue.newTicket") }}
          </RouterLink>
        </template>
      </ListToolbar>
      <EmptyState
        v-if="!listed.rows.length"
        class="mt-3"
        :title="text.trim() || priority ? t('queue.noneFound') : t('queue.noneHere')"
        :text="text.trim() || priority ? t('queue.noneFoundText') : t('queue.noneHereText')"
      >
        <button
          v-if="text.trim() || priority"
          type="button"
          class="btn btn-outline"
          @click="clear"
        >
          {{ t("queue.clear") }}
        </button>
      </EmptyState>
      <section
        v-else
        class="card mt-3 overflow-hidden"
      >
        <table class="w-full table-fixed text-left text-text max-lg:block">
          <thead class="max-lg:sr-only">
            <tr class="border-b border-fv-line">
              <template
                v-for="column in COLUMNS"
                :key="column"
              >
                <th
                  :class="['table-head px-1.5! first:pl-3! xl:px-2! xl:first:pl-4!', column === 'owner' && tab === 'unassigned' ? 'w-20 xl:w-27' : WIDTHS[column]]"
                  :aria-sort="shownSort === column ? (descending ? 'descending' : 'ascending') : undefined"
                >
                  <button
                    type="button"
                    class="inline-flex max-w-full items-center gap-1 font-semibold focus-visible:outline-2 focus-visible:outline-accent"
                    :data-sort="column"
                    @click="sortBy(column)"
                  >
                    <span class="truncate">{{ t(`queue.columns.${column}`) }}</span>
                    <span
                      v-if="shownSort === column"
                      aria-hidden="true"
                    >{{ descending ? "↓" : "↑" }}</span>
                  </button>
                </th>
                <th
                  v-if="column === 'start'"
                  class="table-head w-22 px-1.5! xl:w-26 xl:px-2!"
                >
                  <span class="truncate">{{ t("queue.columns.paid") }}</span>
                </th>
              </template>
            </tr>
          </thead>
          <tbody
            ref="body"
            class="max-lg:block"
          >
            <tr
              v-for="row in listed.rows"
              :key="row.id"
              class="cursor-pointer border-b border-fv-line last:border-b-0 hover:bg-brand-wash focus-within:bg-brand-wash max-lg:flex max-lg:flex-wrap max-lg:items-center max-lg:gap-x-2 max-lg:gap-y-1 max-lg:px-4 max-lg:py-3"
              @click="openRow($event, row.id)"
            >
              <td class="truncate px-1.5 py-2.5 xl:px-2 pl-3! xl:pl-4! max-lg:p-0!">
                <RouterLink
                  class="font-semibold text-accent-text focus-visible:outline-2 focus-visible:outline-accent"
                  :to="{ name: 'desk-ticket', params: { id: row.id } }"
                  :data-ticket="row.id"
                  @click="remember"
                >
                  {{ shortNumber(row.number) }}
                </RouterLink>
              </td>
              <td class="min-w-0 px-1.5 py-2.5 xl:px-2 max-lg:order-1 max-lg:w-full max-lg:p-0">
                <bdi
                  class="block truncate font-semibold text-ink-strong"
                  :title="row.title"
                >{{ row.title }}</bdi>
                <span class="block truncate text-sm text-ink-muted">
                  <bdi>{{ row.client_name }}</bdi>
                  <template v-if="row.site_name"> · <bdi>{{ row.site_name }}</bdi></template>
                  · <bdi>{{ row.product_name ?? t("ticket.productToConfirm") }}</bdi>
                </span>
              </td>
              <td class="truncate px-1.5 py-2.5 xl:px-2 max-lg:order-2 max-lg:p-0">
                <span :class="['pill whitespace-nowrap', DOT, statusPill(row).tone]">{{ statusPill(row).text }}</span>
              </td>
              <td class="truncate px-1.5 py-2.5 xl:px-2 max-lg:order-2 max-lg:p-0">
                <span :class="['pill whitespace-nowrap', DOT, priorityPill(row).tone]">{{ priorityPill(row).text }}</span>
              </td>
              <td class="px-1.5 py-2.5 xl:px-2 max-lg:order-2 max-lg:p-0">
                <span
                  v-if="row.owned"
                  class="flex min-w-0 items-center gap-2"
                >
                  <span
                    class="grid size-6 shrink-0 place-items-center rounded-full bg-brand-wash text-xs font-semibold text-brand-ink"
                    aria-hidden="true"
                  >{{ initials(row.owner_name ?? "") }}</span>
                  <bdi
                    class="truncate max-xl:lg:sr-only"
                    :title="row.owner_name ?? undefined"
                  >{{ row.owner_name?.split(" ")[0] ?? t("ticket.someone") }}</bdi>
                </span>
                <button
                  v-else-if="mayAssign && tab === 'unassigned'"
                  type="button"
                  class="btn btn-outline btn-row"
                  data-assign
                  @click="assign(row.id)"
                >
                  {{ t("ticketLife.assign") }}
                </button>
                <span
                  v-else
                  class="text-ink-muted"
                >{{ t("queue.nobody") }}</span>
              </td>
              <td class="truncate px-1.5 py-2.5 xl:px-2 max-lg:order-3 max-lg:p-0">
                <span class="mr-1 text-xs text-ink-muted lg:hidden">{{ t("queue.columns.cover") }}</span>
                <span :class="['pill whitespace-nowrap', DOT, coverPill(row).tone]">{{ coverPill(row).text }}</span>
              </td>
              <td class="truncate px-1.5 py-2.5 xl:px-2 max-lg:order-3 max-lg:p-0">
                <span class="mr-1 text-xs text-ink-muted lg:hidden">{{ t("queue.columns.start") }}</span>
                <span :class="['pill whitespace-nowrap', DOT, startPill(row).tone]">{{ startPill(row).text }}</span>
              </td>
              <td class="truncate px-1.5 py-2.5 xl:px-2 max-lg:order-3 max-lg:p-0">
                <template v-if="row.paid">
                  <span class="mr-1 text-xs text-ink-muted lg:hidden">{{ t("queue.columns.paid") }}</span>
                  <span :class="['pill whitespace-nowrap', DOT, paidPill(row.paid).tone]">{{ paidPill(row.paid).text }}</span>
                </template>
              </td>
              <td class="px-1.5 py-2.5 xl:px-2 pr-4 max-lg:order-3 max-lg:ml-auto max-lg:p-0">
                <span :class="['pill whitespace-nowrap', duePill(row, now).tone]">{{ duePill(row, now).text }}</span>
                <span class="block truncate text-sm text-ink-muted max-lg:hidden">{{ duePill(row, now).note }}</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="flex flex-wrap items-center justify-between gap-2 border-t border-fv-line px-4 py-2.5 text-sm text-ink-muted">
          <p role="status">
            {{ summary.shown }}
          </p>
          <p class="flex items-center gap-2">
            <button
              v-if="summary.pages > 1"
              type="button"
              class="btn btn-outline btn-row"
              :disabled="summary.at <= 1"
              @click="go({ page: String(summary.at - 1) })"
            >
              {{ t("queue.previous") }}
            </button>
            <span>{{ t("queue.page", { at: String(summary.at), pages: String(summary.pages) }) }}</span>
            <button
              v-if="summary.pages > 1"
              type="button"
              class="btn btn-outline btn-row"
              :disabled="summary.at >= summary.pages"
              @click="go({ page: String(summary.at + 1) })"
            >
              {{ t("queue.next") }}
            </button>
          </p>
        </div>
      </section>
    </template>
  </div>
</template>
