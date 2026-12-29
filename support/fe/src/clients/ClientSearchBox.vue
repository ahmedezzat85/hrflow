<script setup lang="ts">
// The one search box for clients (D-085), used wherever a client is chosen. A combobox with its list under it: the
// focus stays in the field, and the arrows move the highlighted row.
// With `canAdd` the last row is "Add as new" (CLI-3c). The box saves the client and gives it to the parent. Similar clients
// are rows above it: only a hint, so they never take the highlight. A person who may not add sees a note instead.
// The typed text is personal data: it goes only into the body of the request, never into an address or storage.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";

import { useAdding, useSimilar } from "./adding";
import { isName, isPhone, matchParts, type Chosen, type ClientPage, type ClientRow } from "./client";
import ClientInitials from "./ClientInitials.vue";

const props = withDefaults(
  // `label`: what the field is for, when it is not a client. `skip`: a client left out of "Opened last".
  // `without`: a client never offered, also when it is searched for.
  // `compact`: as high as a button, for a page's toolbar. `note`: said under every client that is found.
  defineProps<{ recent?: boolean; focus?: boolean; labelHidden?: boolean; canAdd?: boolean; label?: string; skip?: string;
    without?: string;
    compact?: boolean; note?: string }>(),
  { recent: true, label: undefined, skip: undefined, without: undefined, note: undefined },
);
const emit = defineEmits<{ choose: [client: Chosen]; added: [client: ClientPage] }>();
const text = defineModel<string>({ default: "" });

const PAUSE_MS = 150; // wait for the next key before asking
const MOST_SIMILAR = 3;
const LONGEST_PHONE = 50; // as the column
const id = useId();
const field = ref<HTMLInputElement | null>(null);
const list = ref<HTMLElement | null>(null);
const state = ref<"idle" | "searching" | "ready" | "failed">("idle");
const clients = ref<ClientRow[]>([]);
const total = ref(0);
const exact = ref(false); // a client has exactly the typed name
const active = ref(0);
const phone = ref(""); // typed first and found nobody: the box now asks for the name

const session = useSession();
const add = useAdding();
const { similar, look, forget: forgetSimilar } = useSimilar();
const adding = ref(false);
const problem = ref(""); // why the client was not added
let gone = false;

const typed = computed(() => text.value.trim());
const open = computed(() => state.value !== "idle");
/** The last row: "name" adds the typed name, "phone" keeps the typed number and asks for the name. */
const addRow = computed<"name" | "phone" | null>(() => {
  if (!props.canAdd || state.value !== "ready") return null;
  if (!isPhone(typed.value)) return isName(typed.value) && !exact.value ? "name" : null;
  return total.value === 0 && !phone.value && typed.value.length <= LONGEST_PHONE ? "phone" : null;
});
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const addAt = computed(() => clients.value.length + similar.value.length); // the place of the last row
const rows = computed(() => addAt.value + (addRow.value && mayAdd.value ? 1 : 0));
/** A row keeps its id when others come above it, so a screen reader does not read it again. */
const activeId = computed(() =>
  `${id}-${(clients.value[active.value] ?? similar.value[active.value - clients.value.length])?.id ?? "add"}`);
const shownLabel = computed(() => (phone.value ? t("clientSearch.nameLabel") : props.label ?? t("clientSearch.label")));
const heading = computed(() => {
  if (state.value === "searching") return t("clientSearch.searching");
  if (state.value === "failed") return t("clientSearch.failed");
  if (!typed.value) return t(clients.value.length > 0 ? "clientSearch.recent" : "clientSearch.noRecent");
  if (total.value === 0) return t(isPhone(typed.value) ? "clientSearch.noPhone" : "clientSearch.none");
  if (total.value === 1) return t("clientSearch.one");
  const counts = { total: String(total.value), shown: String(clients.value.length) };
  return t(total.value > clients.value.length ? "clientSearch.more" : "clientSearch.many", counts);
});

let timer: ReturnType<typeof setTimeout> | undefined;
let asked: AbortController | null = null;

/** Drops the question on its way, so that a slow answer never replaces a newer one. */
function forget(): void {
  clearTimeout(timer);
  asked?.abort();
  asked = null;
}

async function ask(): Promise<void> {
  forget();
  const mine = (asked = new AbortController());
  state.value = "searching";
  let found: { total: number; clients: ClientRow[]; exact: boolean } | undefined;
  try {
    found = (await api.POST("/api/clients/search", { body: { text: typed.value, include_archived: false },
      signal: mine.signal })).data;
  } catch {
    // No answer: shown as failed below.
  }
  if (asked !== mine) return;
  const offered = (found?.clients ?? []).filter((client) => client.id !== props.without);
  clients.value = offered.filter((client) => typed.value || client.id !== props.skip);
  total.value = (found?.total ?? 0) - ((found?.clients.length ?? 0) - offered.length);
  exact.value = found?.exact ?? false;
  active.value = 0;
  state.value = found ? "ready" : "failed";
  if (addRow.value === "name" && mayAdd.value) void hint();
}

async function hint(): Promise<void> {
  const found = await look(typed.value, phone.value);
  if (!found) return;
  const onAdd = active.value === addAt.value;
  similar.value = found.filter((s) => clients.value.every((c) => c.id !== s.id)).slice(0, MOST_SIMILAR);
  if (onAdd) active.value = addAt.value;
}

function changed(pause: number): void {
  forget();
  forgetSimilar();
  problem.value = "";
  clients.value = []; // Enter must never choose a row that belongs to an older text
  if (!typed.value && !props.recent) {
    state.value = "idle";
    return;
  }
  state.value = "searching";
  timer = setTimeout(() => void ask(), pause);
}
watch(typed, (now) => changed(now ? PAUSE_MS : 0));

function move(step: number): void {
  const count = rows.value;
  if (count === 0) return;
  active.value = (active.value + step + count) % count;
  void nextTick(() => list.value?.querySelector("[aria-selected='true']")?.scrollIntoView({ block: "nearest" }));
}

async function save(): Promise<void> {
  if (session.savesBlocked) return;
  adding.value = true;
  problem.value = "";
  const done = await add(typed.value, phone.value);
  adding.value = false;
  if (gone) return;
  if ("client" in done) emit("added", done.client);
  else problem.value = "problem" in done ? done.problem : t("client.failed");
}

function chooseRow(n: number): void {
  if (adding.value) return;
  const client = clients.value[n] ?? similar.value[n - clients.value.length];
  if (client) emit("choose", client);
  else if (!mayAdd.value) return;
  else if (addRow.value === "name") void save();
  else if (addRow.value === "phone") {
    phone.value = typed.value;
    text.value = "";
    field.value?.focus();
  }
}

/** Escape clears the text, then the kept number. With neither, it closes the window around the box. */
function clear(): boolean {
  if (adding.value) return true; // the answer is on its way
  if (text.value) text.value = "";
  else if (phone.value) phone.value = "";
  else return false;
  return true;
}

function onKey(event: KeyboardEvent): void {
  if (event.isComposing) return;
  if (event.key === "ArrowDown") move(1);
  else if (event.key === "ArrowUp") move(-1);
  else if (event.key === "Enter") chooseRow(active.value);
  else if (event.key !== "Escape" || !clear()) return;
  event.preventDefault();
  event.stopPropagation();
}

onMounted(() => {
  if (props.focus) field.value?.focus();
  if (typed.value || props.recent) changed(0);
});
onBeforeUnmount(() => {
  gone = true;
  forget();
});
</script>

<template>
  <div>
    <label
      :for="id"
      :class="labelHidden && !phone ? 'sr-only' : 'field-label'"
    >{{ shownLabel }}</label>
    <div class="relative">
      <AppIcon
        name="search"
        class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted"
      />
      <input
        :id="id"
        ref="field"
        v-model="text"
        type="text"
        dir="auto"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="rows > 0 ? 'true' : 'false'"
        :aria-controls="`${id}-list`"
        :aria-activedescendant="rows > 0 ? activeId : undefined"
        :readonly="adding"
        autocomplete="off"
        spellcheck="false"
        maxlength="255"
        :placeholder="t('clientSearch.hint')"
        :class="['field pl-10', compact ? 'md:min-h-8 md:py-1 md:text-md' : 'md:min-h-10']"
        data-testid="client-search"
        @keydown="onKey"
      >
    </div>
    <p
      v-if="phone"
      class="mt-1.5 text-sm text-ink-muted"
      data-testid="kept-phone"
    >
      {{ t("clientSearch.keptPhone") }} <bdi>{{ phone }}</bdi>
    </p>
    <div
      :class="['mt-1.5 overflow-hidden rounded-lg', open ? 'border border-fv-line bg-surface' : '']"
      data-testid="client-results"
      :data-search="state"
    >
      <div
        v-if="open"
        class="flex items-center gap-3 px-3 py-2 text-sm font-semibold text-ink-muted"
      >
        <span>{{ heading }}</span>
        <button
          v-if="state === 'failed'"
          type="button"
          class="link"
          @click="ask"
        >
          {{ t("states.retry") }}
        </button>
      </div>
      <ul
        :id="`${id}-list`"
        ref="list"
        role="listbox"
        :aria-label="t('clients.title')"
        class="max-h-80 overflow-y-auto"
      >
        <li
          v-for="(client, n) in clients"
          :id="`${id}-${client.id}`"
          :key="client.id"
          role="option"
          :aria-selected="n === active ? 'true' : 'false'"
          :class="[
            'flex cursor-pointer items-center gap-3 border-l-4 px-3 py-2',
            n === active ? 'border-accent bg-accent-soft' : 'border-transparent',
          ]"
          @mousedown.prevent
          @mousemove="active = n"
          @click="chooseRow(n)"
        >
          <ClientInitials
            :id="client.id"
            :name="client.name"
          />
          <span class="min-w-0 grow">
            <span class="block truncate">
              <bdi class="font-semibold text-ink-strong"><component
                :is="part.hit ? 'mark' : 'span'"
                v-for="(part, i) in matchParts(client.name, typed)"
                :key="i"
                :class="part.hit ? 'rounded bg-warning-soft text-inherit' : ''"
              >{{ part.text }}</component></bdi>
              <bdi
                v-if="client.name_ar"
                class="ml-2 text-ink-muted"
              >{{ client.name_ar }}</bdi>
            </span>
            <span class="block truncate text-sm text-ink-muted">
              <template
                v-for="(part, i) in [client.city, client.phone, client.main_contact, note].filter(Boolean)"
                :key="i"
              ><template v-if="i > 0"> · </template><bdi>{{ part }}</bdi></template>
            </span>
            <span
              v-if="client.moved_from"
              class="block truncate text-sm text-ink-muted"
            >{{ t("clientSearch.movedHere", { name: client.moved_from }) }}</span>
          </span>
          <kbd
            v-if="n === active"
            aria-hidden="true"
            class="shrink-0 rounded border border-fv-line bg-surface px-1.5 font-body text-xs text-ink-muted max-sm:hidden"
          >{{ t("clientSearch.enter") }}</kbd>
        </li>
        <li
          v-for="(client, n) in similar"
          :id="`${id}-${client.id}`"
          :key="client.id"
          role="option"
          :aria-selected="active === clients.length + n ? 'true' : 'false'"
          :class="[
            'flex cursor-pointer items-center gap-3 border-l-4 bg-fv-area-orange-bg px-3 py-2',
            active === clients.length + n ? 'border-accent' : 'border-transparent',
          ]"
          data-testid="client-similar"
          @mousedown.prevent
          @mousemove="active = clients.length + n"
          @click="chooseRow(clients.length + n)"
        >
          <span class="tile text-fv-area-orange-ink"><AppIcon name="warning" /></span>
          <span class="min-w-0 grow">
            <bdi class="block break-words font-semibold text-ink-strong">{{ client.city
              ? t("clientSearch.similarCity", { name: client.name, city: client.city })
              : t("clientSearch.similar", { name: client.name }) }}</bdi>
            <span class="block text-sm text-text">{{
              t(client.archived ? "clientSearch.samePlaceArchived" : "clientSearch.samePlace")
            }}</span>
          </span>
          <span
            :class="['shrink-0 text-sm font-semibold text-accent-text', active === clients.length + n ? 'underline' : '']"
          >{{ t("clientSearch.openThis") }}</span>
        </li>
        <li
          v-if="addRow && mayAdd"
          :id="`${id}-add`"
          role="option"
          :aria-disabled="session.savesBlocked || adding ? 'true' : undefined"
          :aria-selected="active === addAt ? 'true' : 'false'"
          :class="[
            'flex cursor-pointer items-center gap-3 border-l-4 px-3 py-2',
            active === addAt ? 'border-accent bg-accent-soft' : 'border-transparent',
          ]"
          data-testid="client-add"
          @mousedown.prevent
          @mousemove="active = addAt"
          @click="chooseRow(addAt)"
        >
          <span
            aria-hidden="true"
            class="tile bg-fv-area-blue-bg text-fv-area-blue-ink"
          ><AppIcon name="plus" /></span>
          <span class="min-w-0 grow">
            <span class="block truncate font-semibold text-ink-strong">{{
              t(addRow === "name" ? "clientSearch.add" : "clientSearch.addPhone", { text: typed })
            }}</span>
            <span class="block truncate text-sm text-ink-muted">{{
              t(session.savesBlocked ? "signIn.savesOff" : adding ? "clientSearch.adding"
                : addRow === "name" ? "clientSearch.addText" : "clientSearch.addPhoneText")
            }}</span>
          </span>
          <kbd
            v-if="active === addAt"
            aria-hidden="true"
            class="shrink-0 rounded border border-fv-line bg-surface px-1.5 font-body text-xs text-ink-muted max-sm:hidden"
          >{{ t("clientSearch.enter") }}</kbd>
        </li>
      </ul>
      <p
        v-if="addRow && !mayAdd"
        class="border-t border-fv-line px-3 py-2 text-sm text-ink-muted"
        data-testid="cannot-add"
      >
        {{ t("clientSearch.cannotAdd") }}
      </p>
    </div>
    <p
      v-if="problem"
      role="alert"
      class="mt-2 rounded-lg bg-fv-area-danger-bg px-3 py-2 text-sm text-fv-area-danger-ink"
      data-testid="not-added"
    >
      <span class="font-semibold">{{ t("clientSearch.notAdded") }}</span> {{ problem }}
    </p>
    <p
      role="status"
      class="sr-only"
    >
      {{ adding ? t("clientSearch.adding") : open ? [heading, addRow && !mayAdd ? t("clientSearch.cannotAdd") : ""].join(" ") : "" }}
    </p>
    <p
      v-if="rows > 0"
      aria-hidden="true"
      class="mt-2 text-xs text-ink-muted max-sm:hidden"
      data-testid="client-search-keys"
    >
      <kbd class="font-body font-semibold">↑ ↓</kbd> {{ t("clientSearch.move") }}
      <kbd class="ml-3 font-body font-semibold">{{ t("clientSearch.enter") }}</kbd> {{ t("clientSearch.choose") }}
      <kbd class="ml-3 font-body font-semibold">{{ t("clientSearch.escape") }}</kbd> {{ t("clientSearch.clear") }}
    </p>
  </div>
</template>
