<script setup lang="ts">
// The one search box for clients (D-085), used wherever a client is chosen. A combobox with its list under it: the
// focus stays in the field, and the arrows move the highlighted row.
// With `canAdd` the last row is "Add as new". It gives the parent the name, and the phone number when that was typed first
// and found nobody; the parent adds the client (CLI-3c). Without `canAdd` nothing about adding is shown.
// The typed text is personal data: it goes only into the body of the request, never into an address or storage.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { isPhone, matchParts, type ClientRow, type NewClient } from "./client";
import ClientInitials from "./ClientInitials.vue";

const props = withDefaults(
  defineProps<{ recent?: boolean; focus?: boolean; labelHidden?: boolean; canAdd?: boolean }>(),
  { recent: true },
);
const emit = defineEmits<{ choose: [client: ClientRow]; add: [client: NewClient] }>();
const text = defineModel<string>({ default: "" });

const PAUSE_MS = 150; // wait for the next key before asking
const id = useId();
const field = ref<HTMLInputElement | null>(null);
const list = ref<HTMLElement | null>(null);
const state = ref<"idle" | "searching" | "ready" | "failed">("idle");
const clients = ref<ClientRow[]>([]);
const total = ref(0);
const active = ref(0);
const phone = ref(""); // typed first and found nobody: the box now asks for the name

const typed = computed(() => text.value.trim());
const open = computed(() => state.value !== "idle");
/** The last row: "name" adds the typed name, "phone" keeps the typed number and asks for the name. */
const addRow = computed<"name" | "phone" | null>(() => {
  if (!props.canAdd || state.value !== "ready" || !typed.value) return null;
  if (!isPhone(typed.value)) return "name";
  return total.value === 0 && !phone.value ? "phone" : null;
});
const rows = computed(() => clients.value.length + (addRow.value ? 1 : 0));
const label = computed(() => t(phone.value ? "clientSearch.nameLabel" : "clientSearch.label"));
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
  let found: { total: number; clients: ClientRow[] } | undefined;
  try {
    found = (await api.POST("/api/clients/search", { body: { text: typed.value, include_archived: false },
      signal: mine.signal })).data;
  } catch {
    // No answer: shown as failed below.
  }
  if (asked !== mine) return;
  clients.value = found?.clients ?? [];
  total.value = found?.total ?? 0;
  active.value = 0;
  state.value = found ? "ready" : "failed";
}

function changed(pause: number): void {
  forget();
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

function chooseRow(n: number): void {
  const client = clients.value[n];
  if (client) emit("choose", client);
  else if (addRow.value === "name") emit("add", { name: typed.value, phone: phone.value || null });
  else if (addRow.value === "phone") {
    phone.value = typed.value;
    text.value = "";
    field.value?.focus();
  }
}

/** Escape clears the text, then the kept number. With neither, it closes the window around the box. */
function clear(): boolean {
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
onBeforeUnmount(forget);
</script>

<template>
  <div>
    <label
      :for="id"
      :class="labelHidden && !phone ? 'sr-only' : 'mb-1.5 block text-sm font-semibold text-ink-label'"
    >{{ label }}</label>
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
        :aria-activedescendant="rows > 0 ? `${id}-${active}` : undefined"
        autocomplete="off"
        spellcheck="false"
        maxlength="255"
        :placeholder="t('clientSearch.hint')"
        class="w-full rounded-lg border border-field-outline bg-surface py-2.5 pl-10 pr-3 text-ink-strong placeholder:text-ink-muted focus-visible:outline-2 focus-visible:outline-accent"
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
      :class="['mt-1.5 overflow-hidden rounded-lg', open ? 'border border-border bg-surface' : '']"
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
          class="font-semibold text-accent-text underline focus-visible:outline-2 focus-visible:outline-accent"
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
          :id="`${id}-${n}`"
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
                :class="part.hit ? 'rounded-sm bg-warning-soft text-inherit' : ''"
              >{{ part.text }}</component></bdi>
              <bdi
                v-if="client.name_ar"
                class="ml-2 text-ink-muted"
              >{{ client.name_ar }}</bdi>
            </span>
            <span class="block truncate text-sm text-ink-muted">
              <template
                v-for="(part, i) in [client.city, client.phone, client.main_contact].filter(Boolean)"
                :key="i"
              ><template v-if="i > 0"> · </template><bdi>{{ part }}</bdi></template>
            </span>
          </span>
          <kbd
            v-if="n === active"
            aria-hidden="true"
            class="shrink-0 rounded border border-border bg-surface px-1.5 font-body text-xs text-ink-muted max-sm:hidden"
          >{{ t("clientSearch.enter") }}</kbd>
        </li>
        <li
          v-if="addRow"
          :id="`${id}-${clients.length}`"
          role="option"
          :aria-selected="active === clients.length ? 'true' : 'false'"
          :class="[
            'flex cursor-pointer items-center gap-3 border-l-4 px-3 py-2',
            active === clients.length ? 'border-accent bg-accent-soft' : 'border-transparent',
          ]"
          data-testid="client-add"
          @mousedown.prevent
          @mousemove="active = clients.length"
          @click="chooseRow(clients.length)"
        >
          <span
            aria-hidden="true"
            class="grid size-9 shrink-0 place-items-center rounded-lg bg-fv-area-blue-bg text-fv-area-blue-ink"
          ><AppIcon name="plus" /></span>
          <span class="min-w-0 grow">
            <span class="block truncate font-semibold text-ink-strong">{{
              t(addRow === "name" ? "clientSearch.add" : "clientSearch.addPhone", { text: typed })
            }}</span>
            <span class="block truncate text-sm text-ink-muted">{{
              t(addRow === "name" ? "clientSearch.addText" : "clientSearch.addPhoneText")
            }}</span>
          </span>
        </li>
      </ul>
    </div>
    <p
      role="status"
      class="sr-only"
    >
      {{ open ? heading : "" }}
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
