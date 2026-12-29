<script setup lang="ts">
// "SLA and support hours" in Settings (CON-7). Who sees contracts reads it; a manager changes it.
import { computed, nextTick, onMounted, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";
import NoAccessState from "@/shared/states/NoAccessState.vue";

import { PRIORITIES, clock, daysText, duration, usedBy, zoneName, type Sla } from "./sla";
import SlaDialog, { type Change } from "./SlaDialog.vue";

const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.sla.manage") ?? false);

const sla = ref<Sla | null>(null);
const view = ref<"loading" | "ready" | "error" | "no-access">("loading");
const done = ref(""); // what was just confirmed or archived
const banner = ref<HTMLElement | null>(null);
const dialog = ref<InstanceType<typeof SlaDialog> | null>(null);

async function read(): Promise<boolean> {
  try {
    const { data, response } = await api.GET("/api/sla");
    if (data) {
      sla.value = data;
      view.value = "ready";
      return true;
    }
    if (response.status === 403) view.value = "no-access";
  } catch {
    // No answer: the caller decides what to show.
  }
  return false;
}

async function load(): Promise<void> {
  view.value = "loading";
  if (!(await read()) && view.value === "loading") view.value = "error";
}

function change(wanted: Change): void {
  done.value = "";
  void dialog.value?.open(wanted);
}

async function saved(now: Sla, what: string): Promise<void> {
  sla.value = now;
  done.value = what;
  await nextTick();
  banner.value?.focus();
}

const hours = computed(() => sla.value!.hours);
const HEAD = "table-head first:pl-4 last:pr-4";
const CELL = "border-t border-fv-line px-3 py-2 first:pl-4 last:pr-4";

onMounted(load);
</script>

<template>
  <LoadingState v-if="view === 'loading'" />
  <NoAccessState
    v-else-if="view === 'no-access'"
    home-href="/contracts/"
  />
  <ErrorState
    v-else-if="view === 'error'"
    @retry="load"
  />
  <template v-else-if="sla">
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <p class="text-sm text-ink-muted">
        {{ mayChange ? t("sla.intro") : t("sla.introRead") }}
      </p>
      <SaveButton
        v-if="mayChange"
        primary
        class="ml-auto"
        data-testid="new-policy"
        @click="change({ kind: 'new' })"
      >
        {{ t("sla.newPolicy") }}
      </SaveButton>
    </div>

    <p
      v-if="done"
      ref="banner"
      role="status"
      tabindex="-1"
      class="mb-4 flex items-center gap-3 rounded-lg bg-fv-area-green-bg p-4 font-semibold text-fv-area-green-ink"
    >
      <AppIcon name="check" />
      <span class="min-w-0 wrap-anywhere">{{ done }}</span>
    </p>

    <div class="grid gap-4 lg:grid-cols-2">
      <section
        v-for="policy in sla.policies"
        :key="policy.id"
        class="card flex min-w-0 flex-col gap-3 p-4"
        :aria-label="policy.name"
        data-testid="sla-policy"
      >
        <div class="flex flex-wrap items-center gap-3">
          <h2 class="text-lg wrap-anywhere">
            {{ policy.name }}
          </h2>
          <span
            :class="['pill', policy.confirmed ? 'bg-fv-area-green-bg text-fv-area-green-ink'
              : 'bg-fv-area-ochre-bg text-fv-area-ochre-ink']"
          >{{ policy.confirmed ? t("sla.confirmed") : t("sla.notConfirmed") }}</span>
        </div>
        <div class="overflow-hidden rounded-lg border border-fv-line">
          <table class="w-full border-collapse text-left">
            <thead>
              <tr>
                <th
                  v-for="head in (['priorityHead', 'reply', 'solution'] as const)"
                  :key="head"
                  scope="col"
                  :class="HEAD"
                >
                  {{ t(`sla.${head}`) }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="priority in PRIORITIES"
                :key="priority"
              >
                <th
                  scope="row"
                  :class="[CELL, 'font-semibold text-ink-strong']"
                >
                  {{ t(`sla.priority.${priority}`) }}
                </th>
                <td :class="CELL">
                  {{ duration(policy.targets[priority].first_reply_minutes) }}
                </td>
                <td :class="CELL">
                  {{ duration(policy.targets[priority].solution_minutes) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="text-sm text-ink-muted">
          {{ policy.is_default ? t("sla.isDefault") : usedBy(policy.used_by) }}
        </p>
        <div
          v-if="mayChange"
          class="mt-auto flex flex-wrap justify-end gap-2"
        >
          <SaveButton @click="change({ kind: 'edit', id: policy.id })">
            {{ t("sla.edit") }}
          </SaveButton>
          <SaveButton
            v-if="!policy.is_default"
            @click="change({ kind: 'archive', id: policy.id })"
          >
            {{ t("sla.archive") }}
          </SaveButton>
          <SaveButton
            v-if="!policy.confirmed"
            primary
            @click="change({ kind: 'confirm', id: policy.id })"
          >
            {{ t("sla.confirm") }}
          </SaveButton>
        </div>
      </section>
    </div>
    <p
      v-if="sla.archived_names.length"
      class="mt-3 text-sm text-ink-muted wrap-anywhere"
    >
      {{ t("sla.archivedList", { names: sla.archived_names.join(", ") }) }}
    </p>

    <section
      class="card mt-4 flex flex-col gap-3 p-4"
      :aria-label="t('sla.supportHours')"
      data-testid="support-hours"
    >
      <div class="flex flex-wrap items-center gap-3">
        <h2 class="text-lg">
          {{ t("sla.supportHours") }}
        </h2>
        <span
          :class="['pill', hours.confirmed ? 'bg-fv-area-green-bg text-fv-area-green-ink'
            : 'bg-fv-area-ochre-bg text-fv-area-ochre-ink']"
        >{{ hours.confirmed ? t("sla.confirmed") : t("sla.notConfirmed") }}</span>
      </div>
      <dl class="flex flex-wrap gap-x-8 gap-y-2 rounded-lg border border-fv-line p-4">
        <div
          v-for="fact in [
            { label: t('sla.days'), value: daysText(hours.working_days) },
            { label: t('sla.hours'), value: t('sla.fromTo', { from: clock(hours.day_start), to: clock(hours.day_end) }) },
            { label: t('sla.timeZone'), value: zoneName(hours.time_zone) },
          ]"
          :key="fact.label"
        >
          <dt class="text-sm text-ink-muted">
            {{ fact.label }}
          </dt>
          <dd class="font-semibold text-ink-strong">
            {{ fact.value }}
          </dd>
        </div>
      </dl>
      <div
        v-if="mayChange"
        class="flex flex-wrap justify-end gap-2"
      >
        <SaveButton @click="change({ kind: 'editHours' })">
          {{ t("sla.edit") }}
        </SaveButton>
        <SaveButton
          v-if="!hours.confirmed"
          primary
          @click="change({ kind: 'confirmHours' })"
        >
          {{ t("sla.confirm") }}
        </SaveButton>
      </div>
    </section>

    <SlaDialog
      v-if="mayChange"
      ref="dialog"
      :sla="sla"
      :read="read"
      @saved="saved"
    />
  </template>
</template>
