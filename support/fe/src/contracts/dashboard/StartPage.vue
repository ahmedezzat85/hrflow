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

import NewContract from "../NewContract.vue";
import { about, action, chip, when, type Dashboard } from "./dashboard";

const router = useRouter();
const session = useSession();
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayContract = computed(() => session.person?.permissions.has("contracts.agreement.write") ?? false);
const newContract = ref<InstanceType<typeof NewContract> | null>(null);
const data = ref<Dashboard | null>(null);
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

    <ul class="mb-4 grid gap-3 md:grid-cols-3">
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
          <RouterLink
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
