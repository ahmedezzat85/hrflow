<script setup lang="ts">
// "Supported products" (CLI-4): HRFlow's products with our three settings. Names and codes are read-only here.
// On a phone each product is a card; the table roles are written out because the cards change how rows are drawn.
import { computed, onMounted, ref } from "vue";

import { api } from "@/api/client";
import { t } from "@/i18n";
import ReleasePanel from "@/releases/ReleasePanel.vue";
import AppIcon from "@/shared/AppIcon.vue";
import { useSession } from "@/shared/session";
import SaveButton from "@/shared/signin/SaveButton.vue";
import EmptyState from "@/shared/states/EmptyState.vue";
import ErrorState from "@/shared/states/ErrorState.vue";
import LoadingState from "@/shared/states/LoadingState.vue";
import NoAccessState from "@/shared/states/NoAccessState.vue";

import { nameOf, yesNo, type Product } from "./product";
import ProductSettingsDialog from "./ProductSettingsDialog.vue";

const session = useSession();
const mayChange = computed(() => session.person?.permissions.has("contracts.client.write") ?? false);

// The name opens the product's versions (SYS-1); a product in the subscription has none.
const seesVersions = computed(() => ["desk.ticket.read", "desk.release.manage"]
  .some((permission) => session.person?.permissions.has(permission)));
const panel = ref<InstanceType<typeof ReleasePanel> | null>(null);
const products = ref<Product[]>([]);
const view = ref<"loading" | "ready" | "error" | "no-access">("loading");
const dialog = ref<InstanceType<typeof ProductSettingsDialog> | null>(null);

/** Reads the list; false when it did not load. */
async function read(): Promise<boolean> {
  try {
    const { data, response } = await api.GET("/api/products");
    if (data) {
      products.value = data.products;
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

/** After a save the list must show what is stored now, so a failed read is shown and not hidden. */
async function saved(): Promise<void> {
  if (!(await read()) && view.value === "ready") view.value = "error";
}

const settings = (product: Product) => [
  { key: "supported", label: t("products.supported"), on: product.is_supported },
  { key: "included", label: t("products.included"), on: product.included_in_subscription },
];

const CELL = "block py-1 md:table-cell md:border-t md:border-fv-line md:px-3 md:py-2.5 md:align-middle md:first:pl-4 md:last:pr-4";
const HEAD = "table-head first:pl-4 last:pr-4";
const CELL_LABEL = "block text-xs font-semibold text-ink-muted md:hidden";

onMounted(load);
</script>

<template>
  <div class="mb-4">
    <h2
      id="products-heading"
      class="text-lg"
    >
      {{ t("products.heading") }}
    </h2>
    <p class="text-sm text-ink-muted">
      {{ t("products.intro") }}
    </p>
  </div>

  <LoadingState v-if="view === 'loading'" />
  <NoAccessState
    v-else-if="view === 'no-access'"
    home-href="/contracts/"
  />
  <ErrorState
    v-else-if="view === 'error'"
    @retry="load"
  />
  <EmptyState
    v-else-if="!products.length"
    :title="t('products.emptyTitle')"
    :text="t('products.emptyText')"
  />
  <div
    v-else
    class="card overflow-hidden"
  >
    <table
      role="table"
      aria-labelledby="products-heading"
      class="block w-full border-collapse md:table"
    >
      <thead
        role="rowgroup"
        class="sr-only md:not-sr-only md:table-header-group"
      >
        <tr
          role="row"
        >
          <th
            role="columnheader"
            scope="col"
            :class="HEAD"
          >
            {{ t("products.product") }}
          </th>
          <th
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-32']"
          >
            {{ t("products.supported") }}
          </th>
          <th
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-44']"
          >
            {{ t("products.included") }}
          </th>
          <th
            role="columnheader"
            scope="col"
            :class="[HEAD, 'md:w-1/4']"
          >
            {{ t("products.invoiceAs") }}
          </th>
          <th
            v-if="mayChange"
            role="columnheader"
            scope="col"
            :class="HEAD"
          >
            <span class="sr-only">{{ t("products.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody
        role="rowgroup"
        class="block md:table-row-group"
      >
        <tr
          v-for="product in products"
          :key="product.id"
          role="row"
          :data-product="product.id"
          class="block border-t border-fv-line p-4 first:border-t-0 md:table-row md:p-0"
        >
          <th
            role="rowheader"
            scope="row"
            :class="[CELL, 'text-left font-semibold text-ink-strong wrap-anywhere']"
          >
            <button
              v-if="seesVersions && !product.included_in_subscription"
              type="button"
              class="link text-left wrap-anywhere"
              :aria-label="t('versions.openLabel', { name: nameOf(product) })"
              @click="panel?.open({ id: product.id, name: nameOf(product) })"
            >
              {{ nameOf(product) }}
            </button>
            <template v-else>
              {{ nameOf(product) }}
            </template>
            <span
              v-if="product.name.trim() && product.code.trim()"
              class="block text-xs font-normal text-ink-muted"
            >{{ product.code }}</span>
          </th>
          <td
            v-for="setting in settings(product)"
            :key="setting.key"
            role="cell"
            :data-setting="setting.key"
            :class="CELL"
          >
            <span
              aria-hidden="true"
              :class="CELL_LABEL"
            >{{ setting.label }}</span>
            <span
              :class="['inline-flex items-center gap-2 font-semibold',
                       setting.on ? 'text-fv-area-green-ink' : 'text-ink-muted']"
            >
              <span :class="['grid size-6 place-items-center rounded-full', setting.on && 'bg-fv-area-green-bg']">
                <AppIcon :name="setting.on ? 'check' : 'info'" />
              </span>
              {{ yesNo(setting.on) }}
            </span>
          </td>
          <td
            role="cell"
            data-setting="invoice-as"
            :class="[CELL, 'wrap-anywhere']"
          >
            <span
              aria-hidden="true"
              :class="CELL_LABEL"
            >{{ t("products.invoiceAs") }}</span>
            <span
              v-if="!product.invoice_as"
              class="text-ink-muted"
            >{{ t("products.itself") }}</span>
            <span
              v-else-if="product.invoice_as.archived"
              class="flex items-start gap-2"
            >
              <span
                class="grid size-6 shrink-0 place-items-center rounded-full bg-fv-area-ochre-bg text-fv-area-ochre-ink"
              >
                <AppIcon name="warning" />
              </span>
              <span>
                <span class="block font-semibold text-ink-strong">{{ nameOf(product.invoice_as) }}</span>
                <span class="block text-xs text-fv-area-ochre-ink">{{ t("products.archivedShort") }}</span>
              </span>
            </span>
            <template v-else>
              {{ nameOf(product.invoice_as) }}
            </template>
          </td>
          <td
            v-if="mayChange"
            role="cell"
            :class="[CELL, 'max-md:pt-3 md:text-right']"
          >
            <SaveButton
              row
              :aria-label="t('products.changeLabel', { name: nameOf(product) })"
              @click="dialog?.open(product)"
            >
              {{ t("products.change") }}
            </SaveButton>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <ReleasePanel
    v-if="seesVersions"
    ref="panel"
  />

  <ProductSettingsDialog
    v-if="mayChange"
    ref="dialog"
    :products="products"
    :read="read"
    @saved="saved"
  />
</template>
