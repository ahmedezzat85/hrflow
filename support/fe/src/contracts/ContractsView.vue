<script setup lang="ts">
// The contract list (CON-1c): tabs by status (a dropdown on a phone), search by number or client, one row each.
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { api } from "@/api/client";
import ClientInitials from "@/clients/ClientInitials.vue";
import NewClient from "@/clients/NewClient.vue";
import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";
import SelectField from "@/shared/SelectField.vue";
import { useSession } from "@/shared/session";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";

import { dateText, moneyText, siteSummary, STATUS_CHIP, TABS, type ContractList, type ListRow, type Status } from "./contract";
import CoverState from "./CoverState.vue";
import NewContract from "./NewContract.vue";
import QuickView from "./QuickView.vue";

const WAIT_MS = 250;
const router = useRouter();
const session = useSession();
const mayAdd = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);
const mayContract = computed(() => session.person?.permissions.has("contracts.agreement.write") ?? false);
const newContract = ref<InstanceType<typeof NewContract> | null>(null);
const quick = ref<InstanceType<typeof QuickView> | null>(null);
/** A plain click on a wider screen opens the quick view; a phone, a new tab or window go to the page. */
function peek(event: MouseEvent, row: ListRow, go: (event: MouseEvent) => unknown): void {
  const plain = event.button === 0 && !(event.ctrlKey || event.metaKey || event.shiftKey || event.altKey);
  if (!plain || !window.matchMedia("(min-width: 48rem)").matches) {
    void go(event);
    return;
  }
  event.preventDefault();
  quick.value?.open(row);
}
const tab = ref<Status | "">("");
const text = ref("");
const listed = ref<ContractList | null>(null);
const failed = ref(false);
let asked = 0;
let waiting: ReturnType<typeof setTimeout> | undefined;

async function load(): Promise<void> {
  const mine = ++asked;
  failed.value = false;
  try {
    const { data } = await api.POST("/api/agreements/search", { body: { tab: tab.value || null, text: text.value } });
    if (mine !== asked) return; // an older answer, arriving late
    if (data) listed.value = data;
    else failed.value = true;
  } catch {
    if (mine === asked) failed.value = true;
  }
}

const all = computed(() => TABS.reduce((sum, name) => sum + (listed.value?.counts[name] ?? 0), 0));
const tabs = computed(() => [
  { value: "" as const, label: t("contractList.all"), count: all.value },
  ...TABS.map((name) => ({ value: name, label: t(`contractList.status.${name}`), count: listed.value?.counts[name] ?? 0 })),
]);
const options = computed(() => tabs.value.map((one) => ({ value: one.value, label: `${one.label} (${one.count})` })));
const summary = computed(() => {
  const { total = 0, rows = [] } = listed.value ?? {};
  if (total > rows.length) return t("contractList.first", { shown: String(rows.length), count: String(total) });
  return t(total === 1 ? "contractList.one" : "contractList.many", { count: String(total) });
});

watch(tab, () => void load());
watch(text, () => {
  clearTimeout(waiting);
  waiting = setTimeout(() => void load(), WAIT_MS);
});
onMounted(load);
onUnmounted(() => clearTimeout(waiting));
</script>

<template>
  <div>
    <NewContract
      v-if="mayContract"
      ref="newContract"
    />
    <QuickView
      ref="quick"
      @changed="load"
    />
    <ErrorState
      v-if="failed"
      @retry="load"
    />
    <LoadingState v-else-if="!listed" />
    <EmptyState
      v-else-if="all === 0"
      :title="t('contractList.emptyTitle')"
      :text="t('contractList.emptyText')"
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
    </EmptyState>
    <template v-else>
      <div class="mb-4 flex flex-wrap items-center gap-3">
        <div
          class="card flex flex-wrap gap-1 p-1 max-md:hidden"
          role="group"
          :aria-label="t('contractList.statusLabel')"
          data-testid="contract-tabs"
        >
          <button
            v-for="one in tabs"
            :key="one.value"
            type="button"
            :aria-pressed="tab === one.value"
            :class="['btn btn-quiet btn-row', tab === one.value && 'bg-brand-wash text-brand-ink']"
            @click="tab = one.value"
          >
            {{ one.label }} <span class="text-ink-muted">{{ one.count }}</span>
          </button>
        </div>
        <div
          v-if="mayAdd || mayContract"
          class="ml-auto flex gap-2 max-md:hidden"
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
      <input
        v-model="text"
        type="search"
        class="field mb-4 md:max-w-sm"
        maxlength="255"
        autocomplete="off"
        :aria-label="t('contractList.search')"
        :placeholder="t('contractList.search')"
      >
      <div class="mb-4 md:hidden">
        <label
          class="field-label"
          for="contract-status"
        >{{ t("contractList.statusLabel") }}</label>
        <SelectField
          id="contract-status"
          v-model="tab"
          :options="options"
        />
      </div>
      <EmptyState
        v-if="listed.rows.length === 0"
        :title="text.trim() ? t('contractList.noneFound', { text: text.trim() }) : t('contractList.noneHere')"
        :text="t('contractList.noneText')"
      >
        <button
          v-if="text.trim()"
          type="button"
          class="btn btn-outline"
          @click="text = ''"
        >
          {{ t("contractList.clear") }}
        </button>
      </EmptyState>
      <template v-else>
        <div class="card overflow-hidden">
          <table class="w-full text-left text-text xl:table-fixed">
            <thead class="max-xl:sr-only">
              <tr class="border-b border-fv-line">
                <th class="table-head w-[30%] pl-4">
                  {{ t("contractList.contract") }}
                </th>
                <th class="table-head w-[19%]">
                  {{ t("contractList.products") }}
                </th>
                <th class="table-head w-[21%]">
                  {{ t("contractList.cover") }}
                </th>
                <th class="table-head">
                  {{ t("contractList.ends") }}
                </th>
                <th class="table-head w-[18%]">
                  {{ t("contractList.total") }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in listed.rows"
                :key="row.id"
                class="border-b border-fv-line align-top last:border-b-0 max-xl:block max-xl:px-4 max-xl:py-3"
              >
                <td class="px-3 py-3 pl-4 max-xl:block max-xl:p-0">
                  <span class="flex items-start gap-3">
                    <ClientInitials
                      :id="row.client_id"
                      :name="row.client_name"
                      class="max-md:hidden"
                    />
                    <span class="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 wrap-break-word xl:block">
                      <RouterLink
                        v-slot="{ href, navigate }"
                        :to="{ name: 'contracts-contract', params: { id: row.id } }"
                        custom
                      >
                        <a
                          :href="href"
                          class="link font-semibold xl:block"
                          :aria-describedby="`number-${row.id}`"
                          @click="peek($event, row, navigate)"
                        >
                          <bdi>{{ row.client_name }}</bdi>
                        </a>
                      </RouterLink>
                      <span class="order-last block w-full text-sm text-ink-muted">
                        <span
                          :id="`number-${row.id}`"
                          class="font-semibold"
                        >{{ row.number }}</span> · <bdi>{{ siteSummary(row.sites) }}</bdi>
                      </span>
                      <span :class="['pill inline-block xl:mt-1', STATUS_CHIP[row.status as Status]]">
                        {{ t(`contractList.status.${row.status as Status}`) }}
                      </span>
                    </span>
                  </span>
                </td>
                <td class="px-3 py-3 wrap-break-word max-xl:hidden">
                  <template v-if="row.products.length">
                    <bdi class="line-clamp-2">{{ row.products[0] }}</bdi>
                    <span
                      v-if="row.products.length > 1"
                      class="block text-sm text-ink-muted"
                    >{{ t("contractList.more", { count: String(row.products.length - 1) }) }}</span>
                  </template>
                  <span
                    v-else
                    class="text-ink-muted"
                  >{{ t("contractList.noProducts") }}</span>
                </td>
                <td class="px-3 py-3 max-xl:block max-xl:px-0 max-xl:py-1">
                  <CoverState :cover="row.cover" />
                </td>
                <td class="px-3 py-3 max-xl:inline max-xl:p-0 max-xl:text-sm max-xl:text-ink-muted">
                  <template v-if="row.end_date">
                    <span class="xl:hidden">{{ t("contractList.endsOn", { date: dateText(row.end_date) }) }}</span>
                    <span class="max-xl:hidden">{{ dateText(row.end_date) }}</span>
                  </template>
                  <template v-else>
                    {{ t("contractList.noDate") }}
                  </template>
                </td>
                <td class="px-3 py-3 max-xl:inline max-xl:p-0 max-xl:text-sm max-xl:text-ink-muted">
                  <span class="xl:hidden"> · </span>
                  <template v-if="row.total !== null">
                    <span class="wrap-anywhere">{{ moneyText(row.total, row.currency) }}</span>{{ " " }}
                    <span class="text-ink-muted xl:block md:text-sm">{{ t("contractList.beforeTax") }}</span>
                  </template>
                  <span
                    v-else
                    class="text-ink-muted"
                  >{{ t("contractList.notPriced") }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p
          class="mt-2 text-sm text-ink-muted"
          role="status"
        >
          {{ summary }}
        </p>
      </template>
    </template>
  </div>
</template>
