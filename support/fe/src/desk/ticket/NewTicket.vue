<script setup lang="ts">
// "New ticket" (TKT-1): a window to fill in while the caller talks. The cover answer is the backend's, asked again
// when the client, the kind of work or the first contact changes. Nothing typed goes into an address or storage.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { api } from "@/api/client";
import type { Chosen, ClientPage } from "@/clients/client";
import ClientSearchBox from "@/clients/ClientSearchBox.vue";
import { t, type TextKey } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import AppIcon from "@/shared/AppIcon.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";

import CoverMark from "./CoverMark.vue";
import ProductChoice, { type Picked } from "./ProductChoice.vue";
import SegmentedChoice from "./SegmentedChoice.vue";
import { mayStart, shown, TONES, type CameBy, type NewTicketBody, type Priority, type TicketCover, type TicketForm,
  type WorkKind } from "./ticket";

const router = useRouter();
const route = useRoute();
const session = useSession();
const uid = useId();
const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const mayRead = computed(() => session.person?.permissions.has("contracts.client.read") ?? false);

const client = ref<(Pick<Chosen, "id" | "name"> & { added: boolean }) | null>(null);
const picked = ref<Picked>({ choice: "", siteId: "", otherId: "" });
const caller = ref("");
const title = ref("");
const description = ref("");
const cameBy = ref<CameBy | "">("phone");
const when = ref<"now" | "earlier" | "">("now");
const day = ref("");
const time = ref("");
const kind = ref<"problem" | "request" | "planned" | "">("problem");
const planned = ref<"installation" | "upgrade" | "">("");
const priority = ref<Priority | "">("normal");

const form = ref<TicketForm | null>(null);
const formState = ref<"idle" | "loading" | "ready" | "failed">("idle");
const saving = ref(false);
const problem = ref("");
const opened = ref(false); // an earlier try was saved, with other text

// One id for this window: pressing twice, or again after a lost answer, makes one ticket.
const ticketId = crypto.randomUUID();

/** The kind of work the backend knows; "" while "New installation or Upgrade" is not said. */
const workKind = computed<WorkKind | "">(() => (kind.value === "planned" ? planned.value : kind.value));
const today = () => new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD in the reader's time
/** Null: now. "": "Earlier" is not filled in yet. */
const firstContact = computed<string | null>(() => {
  if (when.value !== "earlier") return null;
  const at = new Date(`${day.value}T${time.value}`);
  return day.value && time.value && !Number.isNaN(at.getTime()) ? at.toISOString() : "";
});
const later = computed(() => !!firstContact.value && new Date(firstContact.value).getTime() > Date.now() + 60_000);

let asked: AbortController | null = null;
async function ask(): Promise<void> {
  asked?.abort();
  asked = null;
  if (!client.value) return;
  const mine = (asked = new AbortController());
  formState.value = "loading";
  let found: TicketForm | undefined;
  try {
    found = (await api.GET("/api/desk/ticket-form/{client_id}", {
      params: { path: { client_id: client.value.id }, query: { work_kind: workKind.value || "problem",
        ...(picked.value.siteId ? { site_id: picked.value.siteId } : {}),
        ...(firstContact.value && !later.value ? { first_contact_at: firstContact.value } : {}) } },
      signal: mine.signal })).data;
  } catch {
    // Shown as failed below.
  }
  if (asked !== mine) return;
  // Filled in from a link: the name comes with the answer. A client it cannot answer for is searched instead.
  if (!client.value.name) {
    if (!found) return change();
    client.value.name = found.client.name;
  }
  if (found && picked.value.siteId && !found.sites.some((s) => s.id === picked.value.siteId)) picked.value.siteId = "";
  form.value = found ?? null;
  formState.value = found ? "ready" : "failed";
}
watch([() => client.value?.id, () => picked.value.siteId, workKind, firstContact], () => void ask());
onBeforeUnmount(() => asked?.abort());

function choose(found: Pick<Chosen, "id" | "name">, added = false): void {
  form.value = null;
  picked.value = { choice: "", siteId: "", otherId: "" };
  caller.value = "";
  problem.value = "";
  client.value = { id: found.id, name: found.name, added };
  void nextTick(() => document.getElementById(`${uid}-title`)?.focus());
}
const added = (page: ClientPage) => choose(page, true);
function change(): void {
  client.value = null;
  form.value = null;
  formState.value = "idle";
}

const callers = computed(() => (form.value?.contacts ?? []).map((c) => ({
  id: c.id, name: c.name,
  label: c.distributor_name ? t("ticket.distributorPerson", { name: c.name, distributor: c.distributor_name }) : c.name })));
const known = computed(() => {
  const typed = caller.value.trim();
  return callers.value.find((c) => c.label === typed) ?? callers.value.find((c) => c.name === typed);
});
const unlisted = computed(() => !!caller.value.trim() && !known.value && !form.value?.may_add);

const line = computed(() => form.value?.lines.find((l) => l.id === picked.value.choice));
/** The answer for what is chosen, or null while there is nothing to say. */
const answer = computed<TicketCover | null>(() => {
  if (formState.value !== "ready" || !form.value) return null;
  if (picked.value.choice === "unknown") return { result: "to_confirm", reason_code: "product_unknown" } as TicketCover;
  if (picked.value.choice === "other") return form.value.products.find((p) => p.id === picked.value.otherId)?.cover ?? null;
  return line.value?.cover ?? null;
});
const START = { yes: "ticket.startNow", critical: "ticket.startCritical", price: "ticket.startPrice" } as const;

/** The first thing still missing, or "" when the ticket can be opened. */
const missing = computed<TextKey | "">(() => {
  if (!client.value) return "ticket.needClient";
  if (formState.value !== "ready" || !form.value) return "ticket.needCover";
  if (!picked.value.choice || (picked.value.choice === "other" && !picked.value.otherId)) return "ticket.needProduct";
  if (picked.value.choice === "other" && form.value.sites.length > 1 && !picked.value.siteId) return "ticket.needSite";
  if (unlisted.value) return "ticket.needListed";
  if (!title.value.trim()) return "ticket.needTitle";
  if (firstContact.value === "") return "ticket.needTime";
  if (later.value) return "ticket.laterThanNow";
  return workKind.value ? "" : "ticket.needKind";
});

const REFUSED: Record<string, TextKey> = {
  "client is archived": "ticket.archived",
  "first contact is later than now": "ticket.laterThanNow",
  "first contact is too long ago": "ticket.tooOld",
  "site is needed": "ticket.needSite",
  "may not change the client": "ticket.mayNotChange",
};

async function save(): Promise<void> {
  if (saving.value || session.savesBlocked) return;
  problem.value = "";
  opened.value = false;
  if (missing.value) {
    problem.value = t(missing.value);
    return;
  }
  const chosen = line.value;
  const body: NewTicketBody = {
    id: ticketId, client_id: client.value!.id,
    site_id: chosen?.site_id ?? picked.value.siteId,
    product_id: chosen?.product_id ?? (picked.value.choice === "other" ? picked.value.otherId : ""),
    title: title.value.trim(), description: description.value.trim(), came_by: cameBy.value as CameBy,
    work_kind: workKind.value as WorkKind, priority: priority.value as Priority, first_contact_at: firstContact.value,
    linked_to_id: typeof route.query.linked === "string" ? route.query.linked : "",
    contact_id: known.value?.id ?? "", contact_name: known.value ? "" : caller.value.trim(),
  };
  saving.value = true;
  try {
    const { data, error } = await api.POST("/api/desk/tickets", { body });
    if (data) {
      await router.replace({ name: "desk-ticket", params: { id: data.id } });
      return;
    }
    const detail = String((error as { detail?: unknown } | undefined)?.detail ?? "");
    opened.value = detail === "already added";
    problem.value = t(opened.value ? "ticket.alreadyOpened" : (REFUSED[detail] ?? "ticket.failed"));
  } catch {
    problem.value = t("ticket.failed");
  }
  saving.value = false;
}

function onKey(event: KeyboardEvent): void {
  if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || event.isComposing) return;
  event.preventDefault();
  event.stopPropagation();
  void save();
}

function leave(): void {
  if (window.history.state?.back) router.back();
  else void router.push({ name: "desk-home" });
}
/** /desk/new?client=…&site=… (from a client's or a site's page): ids only, nothing typed. */
function filledIn(): void {
  const { client: of, site } = route.query;
  if (!mayRead.value || typeof of !== "string" || !of) return;
  choose({ id: of, name: "" });
  if (typeof site === "string") picked.value.siteId = site;
}
onMounted(() => {
  void dialog.value?.open();
  filledIn();
});
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="edit"
    wide
    :locked="saving"
    :title="t('menu.newTicket')"
    :text="t('ticket.windowText')"
    @closed="leave"
  >
    <p
      v-if="!mayRead"
      data-testid="ticket-no-clients"
    >
      {{ t("ticket.noClients") }}
    </p>
    <div
      v-else
      class="grid gap-x-6 gap-y-5 md:grid-cols-2"
      data-testid="new-ticket"
      @keydown.capture="onKey"
    >
      <div
        v-if="problem"
        class="flex flex-col gap-2 md:col-span-2"
      >
        <NotSaved
          :key="problem"
          :title="t('ticket.notOpened')"
          :text="problem"
        />
        <RouterLink
          v-if="opened"
          class="link"
          :to="{ name: 'desk-ticket', params: { id: ticketId } }"
        >
          {{ t("ticket.openIt") }}
        </RouterLink>
      </div>

      <div class="flex min-w-0 flex-col gap-4">
        <h3 class="text-lg">
          {{ t("ticket.who") }}
        </h3>
        <div v-if="client">
          <span class="field-label">{{ t("ticket.client") }}</span>
          <div class="flex items-center gap-2 rounded-lg border border-fv-line px-3 py-1">
            <p
              class="min-w-0 grow text-md text-ink-strong wrap-anywhere"
              data-testid="ticket-client"
            >
              <bdi class="font-semibold">{{ client.name }}</bdi>
              <span
                v-if="client.added"
                class="text-text"
              > {{ t("ticket.addedNow") }}</span>
            </p>
            <button
              type="button"
              class="btn-icon"
              :aria-label="t('ticket.changeClient')"
              @click="change"
            >
              <AppIcon name="close" />
            </button>
          </div>
        </div>
        <ClientSearchBox
          v-else
          focus
          can-add
          :label="t('ticket.findClient')"
          @choose="choose($event)"
          @added="added"
        />
        <p
          v-if="formState === 'loading' && !form"
          role="status"
          class="text-sm text-ink-muted"
        >
          {{ t("cover.reading") }}
        </p>
        <p
          v-if="formState === 'failed'"
          role="alert"
          class="text-sm"
        >
          {{ t("cover.failed") }}
          <button
            type="button"
            class="link"
            @click="ask"
          >
            {{ t("states.retry") }}
          </button>
        </p>
        <template v-if="client && form">
          <ProductChoice
            v-model="picked"
            :form="form"
          />
          <div
            aria-live="polite"
            data-testid="ticket-cover"
          >
            <div
              v-if="answer && priority"
              :class="['flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg p-3', TONES[shown(answer).tone]]"
            >
              <CoverMark :cover="shown(answer)" />
              <div class="min-w-0 grow basis-48">
                <p class="text-md font-semibold">
                  {{ t(START[mayStart(answer, priority)]) }}
                </p>
                <p class="text-sm wrap-anywhere">
                  {{ shown(answer).detail }}
                  <template v-if="line?.distributor_name">
                    · {{ t("ticket.boughtThrough", { name: line.distributor_name }) }}
                  </template>
                </p>
              </div>
            </div>
          </div>
          <div>
            <label
              :for="`${uid}-caller`"
              class="field-label"
            >{{ t("ticket.caller") }}</label>
            <input
              :id="`${uid}-caller`"
              v-model="caller"
              class="field"
              dir="auto"
              autocomplete="off"
              maxlength="200"
              :list="`${uid}-callers`"
              :aria-describedby="`${uid}-caller-note`"
            >
            <datalist :id="`${uid}-callers`">
              <option
                v-for="person in callers"
                :key="person.id"
                :value="person.label"
              />
            </datalist>
            <p
              :id="`${uid}-caller-note`"
              class="mt-1 text-xs text-ink-muted"
            >
              {{ t(form.may_add ? "ticket.callerNote" : "ticket.callerListed") }}
            </p>
          </div>
        </template>
      </div>

      <div class="flex min-w-0 flex-col gap-4">
        <h3 class="text-lg">
          {{ t("ticket.what") }}
        </h3>
        <div>
          <label
            :for="`${uid}-title`"
            class="field-label"
          >{{ t("ticket.title") }}</label>
          <input
            :id="`${uid}-title`"
            v-model="title"
            class="field"
            dir="auto"
            required
            maxlength="200"
            autocomplete="off"
          >
        </div>
        <div>
          <label
            :for="`${uid}-happened`"
            class="field-label"
          >{{ t("ticket.happened") }}</label>
          <textarea
            :id="`${uid}-happened`"
            v-model="description"
            class="field"
            dir="auto"
            rows="3"
            maxlength="10000"
            :placeholder="t('ticket.happenedHint')"
            :aria-describedby="`${uid}-patient`"
          />
          <p
            :id="`${uid}-patient`"
            class="mt-1 text-xs text-ink-muted"
          >
            {{ t("ticket.noPatient") }}
          </p>
        </div>
        <SegmentedChoice
          v-model="cameBy"
          :label="t('ticket.cameBy')"
          :options="(['phone', 'email', 'chat', 'internal'] as const).map((v) => ({ value: v, label: t(`ticket.came.${v}`) }))"
        />
        <SegmentedChoice
          v-model="when"
          :label="t('ticket.firstContact')"
          :options="(['now', 'earlier'] as const).map((v) => ({ value: v, label: t(`ticket.when.${v}`) }))"
        />
        <div
          v-if="when === 'earlier'"
          class="grid grid-cols-2 gap-3"
        >
          <div>
            <label
              :for="`${uid}-day`"
              class="field-label"
            >{{ t("ticket.day") }}</label>
            <input
              :id="`${uid}-day`"
              v-model="day"
              type="date"
              class="field"
              :max="today()"
            >
          </div>
          <div>
            <label
              :for="`${uid}-time`"
              class="field-label"
            >{{ t("ticket.time") }}</label>
            <input
              :id="`${uid}-time`"
              v-model="time"
              type="time"
              class="field"
            >
          </div>
          <p
            v-if="later"
            role="alert"
            class="col-span-2 text-sm text-danger"
          >
            {{ t("ticket.laterThanNow") }}
          </p>
        </div>
        <SegmentedChoice
          v-model="kind"
          :label="t('ticket.kind')"
          :note="t('ticket.kindNote')"
          :options="(['problem', 'request', 'planned'] as const).map((v) => ({ value: v, label: t(`ticket.kinds.${v}`) }))"
        />
        <SegmentedChoice
          v-if="kind === 'planned'"
          v-model="planned"
          label-hidden
          :label="t('ticket.plannedKind')"
          :options="(['installation', 'upgrade'] as const).map((v) => ({ value: v, label: t(`ticket.kinds.${v}`) }))"
        />
        <SegmentedChoice
          v-model="priority"
          :label="t('ticket.urgent')"
          :note="t('ticket.urgentNote')"
          :options="(['normal', 'high', 'critical'] as const).map((v) => ({ value: v, label: t(`ticket.priorities.${v}`) }))"
        />
      </div>
    </div>
    <template #buttons>
      <p class="mr-auto self-center text-xs text-ink-muted max-sm:hidden">
        <kbd class="font-body font-semibold">{{ t("ticket.keys") }}</kbd> {{ t("ticket.keysDo") }}
      </p>
      <button
        type="button"
        class="btn btn-quiet"
        :disabled="saving"
        @click="dialog?.close()"
      >
        {{ t("ticket.cancel") }}
      </button>
      <SaveButton
        v-if="mayRead"
        primary
        :disabled="saving"
        @click="save"
      >
        {{ t("ticket.open") }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
