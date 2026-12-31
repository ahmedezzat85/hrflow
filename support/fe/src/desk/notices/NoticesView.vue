<script setup lang="ts">
// The Notifications page (TKT-7): what the person was told, newest first. Opening the ticket reads its notices.
// The list reads itself again, without counting as something the person did.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api, BACKGROUND } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import EntryText from "../ticket/thread/EntryText.vue";
import { REFRESH_MS, unread } from "./notices";

type Listed = components["schemas"]["NoticeList"];
type Row = components["schemas"]["NoticeRow"];

const router = useRouter();
const listed = ref<Listed | null>(null);
const failed = ref(false);
const page = ref(1);
let asked = 0;
let timer: ReturnType<typeof setInterval> | undefined;

/** `quiet`: the list reading itself again. It keeps what is shown when it fails. */
async function load(quiet = false): Promise<void> {
  const mine = ++asked;
  if (!quiet) failed.value = false;
  const answer = await api.POST("/api/desk/notices/search", {
    body: { page: page.value },
    headers: quiet ? BACKGROUND : {},
  }).catch(() => null);
  if (mine !== asked) return; // an older answer, arriving late
  if (!answer?.data) {
    if (!quiet) failed.value = true;
    return;
  }
  listed.value = answer.data;
  page.value = answer.data.page;
  unread.value = answer.data.unread;
  failed.value = false;
}

const again = (): void => {
  if (document.visibilityState === "visible") void load(true);
};

function turn(to: number): void {
  page.value = to;
  void load();
}

onMounted(() => {
  document.addEventListener("visibilitychange", again);
  timer = setInterval(again, REFRESH_MS);
  void load();
});
onBeforeUnmount(() => {
  asked += 1;
  clearInterval(timer);
  document.removeEventListener("visibilitychange", again);
});

const pages = computed(() => Math.max(1, Math.ceil((listed.value?.total ?? 0) / (listed.value?.page_size ?? 1))));

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
function when(iso: string): string {
  const at = new Date(iso);
  const date = at.toDateString() === new Date().toDateString() ? t("notices.today") : day.format(at);
  return `${date} ${clock.format(at)}`;
}

function comment(row: Row): string {
  if (row.kind === "new_ticket") return t(row.owned ? "notices.newTicket" : "notices.newTicketUnowned");
  if (row.kind === "assigned") return t("notices.assigned");
  if (row.kind === "waiting_reminder") return t(`notices.waiting.${row.wait_reason ?? "over"}`);
  if (row.kind === "price_reminder") return t("notices.priceReminder");
  const kind = row.kind === "deadline_near" ? "deadline_near" : "deadline_missed";
  return t(`notices.${kind}.${row.clock ?? "solution"}`);
}

/** Who it is from: a person, or what made it by itself. */
function from(row: Row): string {
  if (row.kind === "waiting_reminder" || row.kind === "price_reminder") return t("notices.reminder");
  if (row.kind === "deadline_near" || row.kind === "deadline_missed") return t("notices.deadline");
  return row.author ?? t("ticket.someone");
}

/** A click anywhere in a row is a click on its link, for the mouse; the keyboard has the link itself. */
function openRow(event: MouseEvent, id: string): void {
  const at = event.target instanceof Element ? event.target : null;
  if (at?.closest("a, button") || window.getSelection()?.toString()) return;
  void router.push({ name: "desk-ticket", params: { id } });
}

const COLUMNS = [
  ["ticket", "w-36"], ["what", "w-[26%]"], ["from", "w-32"], ["comment", ""], ["state", "w-24"], ["when", "w-28"],
] as const;
</script>

<template>
  <div data-testid="notices">
    <ErrorState
      v-if="failed"
      @retry="load()"
    />
    <LoadingState v-else-if="!listed" />
    <EmptyState
      v-else-if="!listed.total"
      :title="t('notices.emptyTitle')"
      :text="t('notices.emptyText')"
    />
    <section
      v-else
      class="card overflow-hidden"
    >
      <table class="w-full table-fixed text-left text-text max-lg:block">
        <thead class="max-lg:sr-only">
          <tr class="border-b border-fv-line">
            <th
              v-for="[column, width] in COLUMNS"
              :key="column"
              :class="['table-head px-2! first:pl-4!', width]"
            >
              <span :class="{ 'sr-only': column === 'state' }">{{ t(`notices.columns.${column}`) }}</span>
            </th>
          </tr>
        </thead>
        <tbody class="max-lg:block">
          <tr
            v-for="row in listed.rows"
            :key="row.id"
            class="cursor-pointer border-b border-fv-line last:border-b-0 hover:bg-brand-wash focus-within:bg-brand-wash max-lg:flex max-lg:flex-wrap max-lg:items-center max-lg:gap-x-2 max-lg:gap-y-1 max-lg:px-4 max-lg:py-3"
            :data-kind="row.kind"
            @click="openRow($event, row.ticket_id)"
          >
            <td class="px-2 py-2.5 pl-4! whitespace-nowrap max-lg:p-0!">
              <RouterLink
                class="font-semibold text-accent-text focus-visible:outline-2 focus-visible:outline-accent"
                :to="{ name: 'desk-ticket', params: { id: row.ticket_id } }"
              >
                {{ row.number }}
              </RouterLink>
            </td>
            <td class="min-w-0 px-2 py-2.5 max-lg:order-1 max-lg:w-full max-lg:p-0">
              <bdi class="block font-semibold text-ink-strong wrap-anywhere">{{ row.title }}</bdi>
              <bdi class="block text-sm text-ink-muted">{{ row.client_name }}</bdi>
            </td>
            <td class="px-2 py-2.5 wrap-anywhere max-lg:order-2 max-lg:p-0">
              <bdi>{{ from(row) }}</bdi>
            </td>
            <td class="px-2 py-2.5 max-lg:order-3 max-lg:w-full max-lg:p-0">
              <EntryText
                v-if="row.kind === 'mentioned' && row.text"
                class="line-clamp-3"
                :text="row.text"
                :names="row.mentions.map((each) => each.name)"
              />
              <span v-else>{{ comment(row) }}</span>
            </td>
            <td class="px-2 py-2.5 max-lg:ml-auto max-lg:p-0">
              <span :class="row.read ? 'text-ink-muted' : 'pill bg-info-soft text-info'">{{ t(row.read ? "notices.read" : "notices.new") }}</span>
            </td>
            <td class="px-2 py-2.5 pr-4 max-lg:order-2 max-lg:p-0">
              {{ when(row.at) }}
            </td>
          </tr>
        </tbody>
      </table>
      <div
        v-if="pages > 1"
        class="flex items-center justify-end gap-2 border-t border-fv-line px-4 py-2.5 text-sm text-ink-muted"
      >
        <button
          type="button"
          class="btn btn-outline btn-row"
          :disabled="page <= 1"
          @click="turn(page - 1)"
        >
          {{ t("queue.previous") }}
        </button>
        <span>{{ t("queue.page", { at: String(page), pages: String(pages) }) }}</span>
        <button
          type="button"
          class="btn btn-outline btn-row"
          :disabled="page >= pages"
          @click="turn(page + 1)"
        >
          {{ t("queue.next") }}
        </button>
      </div>
    </section>
  </div>
</template>
