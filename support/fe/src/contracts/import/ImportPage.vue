<script setup lang="ts">
// Import (CON-9a, CON-9b): choose a spreadsheet, see what each row would do, then save all of it or nothing.
// The file stays in this page's memory only, to be checked again and saved.
import { computed, onBeforeUnmount, ref } from "vue";

import { api } from "@/api/client";
import { t, type TextKey } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import LoadingState from "@/shared/states/LoadingState.vue";
import NoAccessState from "@/shared/states/NoAccessState.vue";

import CheckTable from "./CheckTable.vue";
import ImportResult from "./ImportResult.vue";
import { base64Of, MAX_FILE_BYTES, type Preview, type Saved } from "./preview";
import SimilarClients from "./SimilarClients.vue";

const session = useSession();
const mayRelease = computed(() => session.person?.permissions.has("contracts.cover.release") ?? false);

const input = ref<HTMLInputElement | null>(null);
const fileName = ref("");
const found = ref<Preview | null>(null);
const busy = ref(false);
const noAccess = ref(false);
const message = ref("");
const saving = ref(false);
const saved = ref<Saved | null>(null);
const failed = ref<{ title: TextKey; text: string } | null>(null);
// One id for what was checked: pressing again after a lost answer gets the first answer, and saves nothing twice.
let importId = "";
let content = "";
let choices: Record<string, string> = {};
// Each file and each choice is a new run. What an older run still has on its way is dropped.
let run = 0;
let request: AbortController | null = null;

function newRun(): number {
  request?.abort();
  return ++run;
}

onBeforeUnmount(() => {
  newRun();
  content = "";
});

/** Checks the file with the choices made so far. Choices that no longer fit are dropped and the file checked again. */
async function check(mine: number): Promise<void> {
  busy.value = true;
  request = new AbortController();
  try {
    const { data, error, response } = await api.POST("/api/contracts/import/preview",
      { body: { file: content, choices }, signal: request.signal });
    if (mine !== run) return;
    if (data) {
      found.value = data;
      importId = crypto.randomUUID();
      return;
    }
    if (response.status === 409 && Object.keys(choices).length) {
      choices = {};
      message.value = t("import.outOfDate");
      return await check(mine);
    }
    found.value = null;
    if (response.status === 403) noAccess.value = true;
    else if (response.status === 413) message.value = t("import.tooLarge");
    else {
      // A 422 about the file says in plain words what is wrong with it.
      const detail: unknown = response.status === 422 ? error?.detail : null;
      message.value = typeof detail === "string" ? detail : t("import.failed");
    }
  } catch {
    if (mine !== run) return;
    found.value = null;
    message.value = t("import.failed");
  } finally {
    if (mine === run) busy.value = false;
  }
}

async function picked(event: Event): Promise<void> {
  const field = event.target as HTMLInputElement;
  const file = field.files?.[0];
  field.value = ""; // the same file, corrected, can be chosen again
  if (!file) return;
  const mine = newRun();
  found.value = null;
  saved.value = null;
  failed.value = null;
  message.value = "";
  saving.value = false;
  busy.value = false;
  content = "";
  choices = {};
  if (file.size > MAX_FILE_BYTES) {
    message.value = t("import.tooLarge");
    return;
  }
  busy.value = true;
  let read: string;
  try {
    read = await base64Of(file);
  } catch {
    if (mine !== run) return;
    message.value = t("import.failed");
    busy.value = false;
    return;
  }
  if (mine !== run) return;
  content = read;
  fileName.value = file.name;
  await check(mine);
}

async function choose(key: string, value: string): Promise<void> {
  message.value = "";
  failed.value = null;
  choices = { ...choices, [key]: value };
  await check(newRun());
}

/** Saves what is shown. The request is not stopped by leaving the page: the server finishes it either way. */
async function save(): Promise<void> {
  const shownNow = found.value;
  if (!shownNow || saving.value) return;
  const mine = run;
  saving.value = true;
  failed.value = null;
  message.value = "";
  try {
    const { data, error, response } = await api.POST("/api/contracts/import",
      { body: { file: content, choices, seen: shownNow.seen, id: importId } });
    if (mine !== run) return;
    if (data) {
      saved.value = data;
      found.value = null;
      content = "";
      return;
    }
    const detail: unknown = error?.detail;
    const said = typeof detail === "string" ? detail : "";
    if (response.status === 409 || response.status === 422) {
      // Something is no longer as shown: check again, so that what is pressed next is what is true now.
      failed.value = { title: "import.nothing", text: t("import.changedMeanwhile") };
      await check(newRun());
    } else if (response.status === 403 && said) {
      failed.value = { title: "import.nothing", text: said };
    } else {
      failed.value = { title: "import.unfinished", text: t("import.pressAgain") };
    }
  } catch {
    if (mine === run) failed.value = { title: "import.unfinished", text: t("import.pressAgain") };
  } finally {
    saving.value = false;
  }
}

const count = (status: string) => found.value?.counts[status] ?? 0;
const plural = (n: number, one: "errors" | "waits" | "manager" | "new" | "here" | "changed") =>
  t(`import.${one}${n === 1 ? "One" : "Many"}`, { count: String(n) });

const errors = computed(() => count("error"));
const unchosen = computed(() => (found.value?.choices ?? []).some((choice) => !choice.chosen));
const standing = computed(() => !mayRelease.value ? 0 : (found.value?.rows ?? []).filter(
  (row) => row.status === "ready" && (row.situation_key === "cloud" || row.situation_key === "free")).length);
const shown = computed(() => (found.value?.rows ?? []).filter((row) => !errors.value || row.status === "error"));
const fresh = computed(() =>
  count("ready") + count("waits_for_manager") + count("not_covered_yet") + count("no_cover"));
const summary = computed(() => {
  const parts = [plural(fresh.value, "new")];
  if (count("already_here")) parts.push(plural(count("already_here"), "here"));
  if (count("changed")) parts.push(plural(count("changed"), "changed"));
  return `${parts.join(", ")}. ${t("import.currencies")} ${t("import.together")}`;
});
</script>

<template>
  <NoAccessState
    v-if="noAccess"
    home-href="/contracts/"
  />
  <template v-else>
    <ImportResult
      v-if="saved"
      :result="saved"
      :file="fileName"
      @another="input?.click()"
    />

    <div
      v-if="failed"
      role="alert"
      data-testid="import-failed"
      class="mb-4 flex items-start gap-3 rounded-xl bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink"
    >
      <AppIcon name="warning" />
      <div>
        <p class="text-lg font-semibold">
          {{ t(failed.title) }}
        </p>
        <p>{{ failed.text }}</p>
      </div>
    </div>

    <!-- A toolbar over the table: the top bar already names the page, so there is a second title only for a step. -->
    <div
      v-if="!saved"
      class="mb-4 flex flex-wrap items-center justify-between gap-3"
    >
      <div
        v-if="found"
        class="min-w-0"
      >
        <h2 class="text-lg">
          {{ t("import.checkHeading") }}
        </h2>
        <p class="text-sm text-ink-muted wrap-anywhere">
          {{ t("import.nothingSaved", { file: fileName }) }}
        </p>
      </div>
      <p
        v-else
        class="text-ink-muted"
      >
        {{ t("import.intro") }}
      </p>
      <div
        v-if="found"
        class="ml-auto flex flex-wrap gap-3"
      >
        <button
          type="button"
          class="btn btn-outline"
          :disabled="busy || saving"
          @click="input?.click()"
        >
          {{ t("import.another") }}
        </button>
        <button
          v-if="fresh && !errors && !unchosen"
          type="button"
          class="btn btn-fill"
          :disabled="busy || saving"
          @click="save"
        >
          {{ saving ? t("import.importing") : t(fresh === 1 ? "import.saveOne" : "import.saveMany", { count: String(fresh) }) }}
        </button>
      </div>
      <a
        v-else
        href="/api/contracts/import/template"
        download
        class="btn btn-outline ml-auto"
      >
        {{ t("import.template") }}
      </a>
    </div>

    <input
      ref="input"
      type="file"
      accept=".xlsx"
      class="hidden"
      data-hv-file-trigger
      data-testid="import-file"
      @change="picked"
    >

    <p
      v-if="message"
      role="alert"
      class="mb-4 rounded-lg bg-fv-area-danger-bg p-4 font-semibold text-fv-area-danger-ink"
    >
      {{ message }}
    </p>

    <template v-if="found">
      <div
        v-if="errors && !busy"
        data-testid="errors-banner"
        class="mb-4 flex items-start gap-3 rounded-xl bg-fv-area-ochre-bg p-4 text-fv-area-ochre-ink"
      >
        <AppIcon name="warning" />
        <div>
          <p class="text-lg font-semibold">
            {{ plural(errors, "errors") }}
          </p>
          <p>{{ t(unchosen ? "import.errorsChoose" : "import.errorsFix") }}</p>
        </div>
      </div>

      <SimilarClients
        v-if="found.choices.length"
        :choices="found.choices"
        :disabled="busy || saving"
        @choose="choose"
      />

      <template v-if="busy">
        <p
          role="status"
          class="mb-3 text-sm text-ink-muted"
        >
          {{ t("import.checking") }}
        </p>
        <LoadingState />
      </template>
      <template v-else>
        <div
          v-if="!errors && (count('waits_for_manager') || standing)"
          data-testid="managers-note"
          class="mb-4 flex items-start gap-3 px-4"
        >
          <AppIcon name="info" />
          <div>
            <p class="text-lg font-semibold text-ink-strong">
              {{ count("waits_for_manager") ? plural(count("waits_for_manager"), "waits") : plural(standing, "manager") }}
            </p>
            <p>
              {{ count("waits_for_manager") ? t("import.waitsText")
                : t(standing === 1 ? "import.managerTextOne" : "import.managerText") }}
            </p>
          </div>
        </div>

        <CheckTable :rows="shown" />

        <p
          v-if="!errors"
          class="mt-3 text-xs text-ink-muted"
        >
          {{ summary }}
        </p>
      </template>
    </template>

    <LoadingState v-else-if="busy" />
    <div
      v-else-if="!saved"
      class="card flex flex-col items-center gap-2 px-4 py-10 text-center"
    >
      <AppIcon name="import" />
      <h2 class="text-base">
        {{ t("import.chooseTitle") }}
      </h2>
      <p class="text-ink-muted">
        {{ t("import.limits") }}<br>{{ t("import.promise") }}
      </p>
      <button
        type="button"
        class="btn btn-fill mt-2"
        @click="input?.click()"
      >
        {{ t("import.choose") }}
      </button>
    </div>
  </template>
</template>
