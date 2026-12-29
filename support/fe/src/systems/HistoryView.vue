<script setup lang="ts">
// One system's version history, inside the site's panel (SYS-3): what it runs now and every record, newest first. A
// corrected record stays, struck through. Records are only added.
import { computed, onMounted, ref, watch } from "vue";

import { api } from "@/api/client";
import { longDate } from "@/clients/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import RecordForm from "./RecordForm.vue";
import type { Entry, SiteOf, SystemHistory } from "./systems";

const props = defineProps<{ systemId: string; site: SiteOf; mayWrite: boolean }>();
// `changed`: a record was saved, so what the site's cards say may be old.
const emit = defineEmits<{ back: []; changed: [] }>();

const data = ref<SystemHistory | null>(null);
const failed = ref(false);
const form = ref<InstanceType<typeof RecordForm> | null>(null);
const backButton = ref<HTMLButtonElement | null>(null);
// The button that opened this view is gone with the list: the focus moves here.
onMounted(() => backButton.value?.focus());
let asked = 0;

async function read(blank: boolean): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  if (blank) data.value = null;
  const answer = await api.GET("/api/desk/systems/{system_id}/history",
    { params: { path: { system_id: props.systemId } } }).catch(() => ({ data: undefined }));
  if (mine !== asked) return;
  if (answer.data) data.value = answer.data;
  else if (blank) failed.value = true;
}
watch(() => props.systemId, () => void read(true), { immediate: true });

function recorded(now: SystemHistory): void {
  emit("changed");
  if (now.id !== props.systemId) return;
  asked++;
  data.value = now;
}

const fault = computed(() => {
  const now = data.value;
  if (!now?.number || !now.release_state || now.release_state === "normal") return "";
  if (now.release_state === "unsupported") return t("history.unsupported", { number: now.number });
  const known = t("history.knownFault", { number: now.number, fault: now.fault ?? "" });
  return now.fixed_in ? `${known} ${t("history.fixes", { number: now.fixed_in })}` : known;
});

function versions(entry: Entry): string {
  if (!entry.number) return "";
  return entry.from_number ? `${entry.from_number} → ${entry.number}` : entry.number;
}
</script>

<template>
  <div data-testid="system-history">
    <button
      ref="backButton"
      type="button"
      class="link"
      @click="$emit('back')"
    >
      {{ t("history.back") }}
    </button>
    <ErrorState
      v-if="failed"
      @retry="read(true)"
    />
    <LoadingState v-else-if="!data" />
    <template v-else>
      <h3 class="mt-2 font-semibold text-ink-strong wrap-anywhere">
        <bdi>{{ data.product_name }}</bdi>
        <bdi
          v-if="data.name"
          class="block text-sm font-normal text-ink-muted"
        >{{ data.name }}</bdi>
      </h3>
      <div class="mt-3 flex flex-wrap items-end justify-between gap-3">
        <div data-testid="runs-now">
          <p class="text-sm text-ink-muted">
            {{ t("history.runsNow") }}
          </p>
          <p class="flex flex-wrap items-center gap-2">
            <span class="text-lg font-semibold text-ink-strong">{{ data.number ?? t("systems.notRecorded") }}</span>
            <span
              v-if="data.behind !== null"
              :class="['pill', data.behind ? 'bg-warning-soft text-warning' : 'bg-success-soft text-success']"
            >{{ t(data.behind ? "systems.behind" : "systems.current") }}</span>
          </p>
          <p
            v-if="data.behind && data.current_number"
            class="text-sm text-ink-muted"
          >
            {{ t("history.isCurrent", { number: data.current_number }) }}
          </p>
        </div>
        <SaveButton
          v-if="mayWrite && !data.no_longer_in_use_since"
          primary
          @click="form?.open(data)"
        >
          <AppIcon name="plus" />
          {{ t("history.record") }}
        </SaveButton>
      </div>
      <p
        v-if="fault"
        class="mt-3 rounded-lg bg-brand-wash p-3 text-sm text-brand-ink wrap-anywhere"
      >
        <bdi>{{ fault }}</bdi>
      </p>

      <h4 class="mt-4 mb-2 font-semibold text-ink-strong">
        {{ t("history.heading") }}
      </h4>
      <p
        v-if="!data.entries.length"
        class="card p-4 text-sm text-ink-muted"
      >
        {{ t("history.empty") }}
      </p>
      <ol
        v-else
        class="grid gap-3"
      >
        <li
          v-for="entry in data.entries"
          :key="entry.id"
          :data-entry="entry.kind"
          class="grid gap-x-4 border-l-2 border-fv-line pl-3 sm:grid-cols-[8rem_1fr]"
        >
          <p class="text-sm font-semibold text-ink-strong">
            {{ longDate(entry.on) }}
          </p>
          <div class="min-w-0 wrap-anywhere">
            <p class="font-semibold text-ink-strong">
              {{ t(`history.kind.${entry.kind as Entry["kind"] & "upgrade"}`) }}
              <s v-if="entry.corrected">{{ versions(entry) }}</s>
              <span v-else>{{ versions(entry) }}</span>
              <span
                v-if="entry.corrected"
                class="text-sm font-normal text-ink-muted"
              >· {{ t("history.corrected") }}</span>
            </p>
            <p
              v-if="entry.note"
              class="text-sm whitespace-pre-line"
            >
              <bdi>{{ entry.note }}</bdi>
            </p>
            <p
              v-if="entry.by"
              class="text-sm text-ink-muted"
            >
              <bdi>{{ entry.by }}</bdi>
            </p>
          </div>
        </li>
      </ol>
      <p class="mt-3 text-sm text-ink-muted">
        {{ t("history.addOnly") }}
      </p>
    </template>
    <RecordForm
      v-if="mayWrite"
      ref="form"
      :data="data"
      :site="site"
      @recorded="recorded"
      @stale="read(false)"
    />
  </div>
</template>
