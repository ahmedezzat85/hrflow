<script setup lang="ts">
// The three numbers and what needs attention (CON-8).
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api } from "@/api/client";
import ClientInitials from "@/clients/ClientInitials.vue";
import NewClient from "@/clients/NewClient.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import AskInvoice from "../billing/AskInvoice.vue";
import NoteReversal from "../billing/NoteReversal.vue";
import { moneyText } from "../contract";
import NewContract from "../NewContract.vue";
import { about, action, chip, when, type Dashboard, type Item } from "./dashboard";

const router = useRouter();
const session = useSession();
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayContract = computed(() => session.person?.permissions.has("contracts.agreement.write") ?? false);
const newContract = ref<InstanceType<typeof NewContract> | null>(null);
const data = ref<Dashboard | null>(null);
const askForm = ref<InstanceType<typeof AskInvoice> | null>(null);
const noteForm = ref<InstanceType<typeof NoteReversal> | null>(null);
function ask(item: Item): void {
  void askForm.value?.open({ id: item.agreement_id!, number: item.number!, client: item.client_name });
}
function note(item: Item): void {
  void noteForm.value?.open({ id: item.alert_id!, version: item.version!,
    about: `${item.client_name} · ${item.number} · ${moneyText(item.amount!, item.currency!)}` });
}
const failed = ref(false);

async function load(): Promise<void> {
  failed.value = false;
  try {
    const answer = await api.GET("/api/dashboard");
    if (answer.data) data.value = answer.data;
    else failed.value = true;
  } catch {
    failed.value = true;
  }
}
onMounted(load);

const day = computed(() => new Intl.DateTimeFormat("en-GB",
  { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })
  .format(new Date(`${data.value?.today}T00:00:00Z`)).replace(",", ""));

const numbers = computed(() => {
  const { covered = 0, not_covered = 0, ending = 0 } = data.value ?? {};
  return [
    { show: "covered", icon: "check" as const, colour: "bg-fv-area-teal-bg text-fv-area-teal-ink", count: covered,
      label: t(covered === 1 ? "dashboard.coveredOne" : "dashboard.covered"), note: t("dashboard.coveredNote") },
    { show: "not_covered", icon: "clock" as const, colour: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
      count: not_covered, label: t("dashboard.notCovered"), note: t("dashboard.notCoveredNote") },
    { show: "ending", icon: "clock" as const, colour: "bg-fv-area-violet-bg text-fv-area-violet-ink", count: ending,
      label: t(ending === 1 ? "dashboard.endingOne" : "dashboard.ending"), note: t("dashboard.endingNote") },
  ];
});
</script>

<template>
  <NewContract
    v-if="mayContract"
    ref="newContract"
  />
  <AskInvoice
    ref="askForm"
    @tried="load"
  />
  <NoteReversal
    ref="noteForm"
    @tried="load"
  />
  <ErrorState
    v-if="failed"
    @retry="load"
  />
  <LoadingState v-else-if="!data" />
  <div v-else>
    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-lg">
          {{ t("dashboard.heading") }}
        </h2>
        <p class="text-sm text-ink-muted">
          {{ day }}
        </p>
      </div>
      <div
        v-if="mayAdd || mayContract"
        class="ml-auto flex flex-wrap gap-2"
      >
        <NewClient
          v-if="mayAdd"
          @open="(client) => router.push({ name: 'contracts-client', params: { id: client.id } })"
        />
        <button
          v-if="mayContract"
          type="button"
          class="btn btn-fill"
          @click="newContract?.open()"
        >
          <AppIcon name="plus" />{{ t("newContract.title") }}
        </button>
      </div>
    </div>

    <ul :class="['mb-4 grid gap-3', data.unpaid ? 'md:grid-cols-2 xl:grid-cols-4' : 'md:grid-cols-3']">
      <li
        v-for="one in numbers"
        :key="one.show"
      >
        <RouterLink
          :to="{ name: 'contracts-home', query: { show: one.show } }"
          class="card flex h-full items-center gap-3 p-4"
          :data-testid="`number-${one.show}`"
        >
          <span :class="['tile', one.colour]"><AppIcon :name="one.icon" /></span>
          <span class="min-w-0">
            <span class="block text-2xl font-semibold text-ink-strong">{{ one.count }}</span>
            <span class="block font-semibold">{{ one.label }}</span>
            <span class="block text-sm text-ink-muted">{{ one.note }}</span>
          </span>
        </RouterLink>
      </li>
      <li v-if="data.unpaid">
        <RouterLink
          :to="{ name: 'contracts-billing', query: { show: 'unpaid' } }"
          class="card flex h-full items-center gap-3 p-4"
          data-testid="number-unpaid"
        >
          <span class="tile bg-fv-area-danger-bg text-fv-area-danger-ink"><AppIcon name="box" /></span>
          <span class="min-w-0">
            <span
              v-for="one in data.unpaid"
              :key="one.currency"
              class="block text-2xl font-semibold text-ink-strong wrap-anywhere"
            >{{ moneyText(one.amount, one.currency) }}</span>
            <span
              v-if="!data.unpaid.length"
              class="block text-2xl font-semibold text-ink-strong"
            >{{ t("billing.nothing") }}</span>
            <span class="block font-semibold">{{ t("dashboard.unpaid") }}</span>
            <span class="block text-sm text-ink-muted">{{ t("dashboard.unpaidNote") }}</span>
          </span>
        </RouterLink>
      </li>
    </ul>

    <section
      class="card p-4"
      aria-labelledby="attention-heading"
    >
      <h2
        id="attention-heading"
        class="text-lg"
      >
        {{ t("dashboard.attention") }}
        <span class="pill ml-2 border border-fv-line text-ink-muted">{{ data.attention.length }}</span>
      </h2>
      <div
        v-if="!data.attention.length"
        class="flex flex-col items-center gap-1 py-10 text-center"
      >
        <AppIcon name="check" />
        <p class="font-semibold text-ink-strong">
          {{ t("dashboard.quietTitle") }}
        </p>
        <p class="text-ink-muted">
          {{ t("dashboard.quietText") }}
        </p>
      </div>
      <ul
        v-else
        class="mt-3"
      >
        <li
          v-for="(item, index) in data.attention"
          :key="index"
          class="flex flex-col items-start gap-2 border-t border-fv-line py-3 last:pb-0 md:flex-row md:items-center md:gap-4"
        >
          <span class="flex min-w-0 flex-1 items-center gap-3">
            <ClientInitials
              :id="item.client_id"
              :name="item.client_name"
            />
            <span class="min-w-0 wrap-anywhere">
              <bdi class="block font-semibold text-ink-strong">{{ item.client_name }}</bdi>
              <span class="block text-sm text-ink-muted">
                <template
                  v-for="(part, at) in about(item)"
                  :key="at"
                ><template v-if="at"> · </template><bdi>{{ part }}</bdi></template>
              </span>
            </span>
          </span>
          <span class="md:w-72">
            <span :class="['pill inline-block', chip(item).colour]">{{ chip(item).text }}</span>
            <span class="block text-sm text-ink-muted wrap-anywhere">{{ when(item, data.today) }}</span>
          </span>
          <button
            v-if="item.kind === 'no_invoice'"
            type="button"
            class="btn btn-outline"
            :aria-label="`${t('billing.ask.button')}: ${item.client_name}`"
            @click="ask(item)"
          >
            {{ t("billing.ask.button") }}
          </button>
          <button
            v-else-if="item.kind === 'payment_reversed'"
            type="button"
            class="btn btn-outline"
            :aria-label="`${t('billing.note.button')}: ${item.client_name}`"
            @click="note(item)"
          >
            {{ t("billing.note.button") }}
          </button>
          <RouterLink
            v-else
            :to="action(item).to"
            class="btn btn-outline md:w-24"
            :aria-label="`${action(item).label}: ${item.client_name}`"
          >
            {{ action(item).label }}
          </RouterLink>
        </li>
      </ul>
    </section>
  </div>
</template>
