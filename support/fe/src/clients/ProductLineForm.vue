<script setup lang="ts">
// The form to add or edit a product line (CLI-6): the site (asked only when the client has several), the product, how it
// was bought, and the installation date.
import { computed, ref } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { outcome } from "./change";
import type { ClientPage } from "./client";
import ClientInitials from "./ClientInitials.vue";
import DistributorPicker from "./DistributorPicker.vue";
import EditForm from "./EditForm.vue";
import type { FieldGroup, FormField, Said, Saved } from "./form";
import { boughtText, dateText } from "./products";
import type { SavingOptions, Typed } from "./saving";

type Product = components["schemas"]["Product"];
type Seller = { name: string; city: string | null };

const props = defineProps<{ client: ClientPage }>();
const emit = defineEmits<{ changed: [client: ClientPage]; said: [said: Said] }>();

const form = ref<InstanceType<typeof EditForm> | null>(null);
const picker = ref<InstanceType<typeof DistributorPicker> | null>(null);
const target = ref(""); // the line in the form; a new one has an id that is not stored yet
const adding = ref(false);
const atSite = ref(""); // the site a new line starts with
const products = ref<Product[]>([]); // HRFlow's active products; only the supported ones can be chosen
const productsFailed = ref(false);
const sellers = ref<Record<string, Seller>>({}); // the names of the distributors the form has seen
const picking = ref<{ product: string; take: (id: string) => void }>({ product: "", take: () => {} });

const lineOf = (client: ClientPage) => client.products.find((line) => line.id === target.value);
const productName = (client: ClientPage, id: string): string => {
  const found = products.value.find((product) => product.id === id);
  return found ? found.name.trim() || found.code : client.products.find((line) => line.product_id === id)?.product_name ?? "";
};
const sellerOf = (client: ClientPage, id: string): Seller | undefined =>
  sellers.value[id] ?? client.products.find((line) => line.distributor?.id === id)?.distributor ?? undefined;
const text = computed(() => {
  const line = lineOf(props.client);
  return adding.value || !line ? t("client.productFormText") : `${line.product_name} · ${props.client.name}`;
});

const saving: SavingOptions<Typed> = {
  fieldsOf,
  versionsOf: (client) => [lineOf(client)?.version ?? 0],
  send: (typed, from) => {
    const line = lineOf(from);
    const { installed_on, ...rest } = typed as ReturnType<typeof fieldsOf>;
    const bought = rest.bought as "not_set" | "direct" | "distributor";
    // A distributor chosen before "Direct from us" was pressed is kept in the form, but not sent.
    const body = { ...rest, bought, distributor_id: bought === "distributor" ? rest.distributor_id : "", installed_on: installed_on || null };
    const path = { client_id: from.id };
    return outcome(line
      ? api.PUT("/api/clients/{client_id}/products/{line_id}", { params: { path: { ...path, line_id: line.id } }, body: { ...body, version: line.version } })
      : api.POST("/api/clients/{client_id}/products", { params: { path }, body: { ...body, id: target.value } }), t("client.productNeeded"));
  },
  read: (from) => outcome(api.GET("/api/clients/{client_id}", { params: { path: { client_id: from.id } } })),
  changed: (client) => emit("changed", client),
  stop: (client) => (client.archived_at ? t("client.archivedMeanwhile") : adding.value || lineOf(client) ? "" : t("client.lineArchivedMeanwhile")),
};

function fieldsOf(client: ClientPage) {
  const line = lineOf(client);
  return { site_id: line?.site_id ?? atSite.value, product_id: line?.product_id ?? "", bought: line?.bought ?? "not_set",
    distributor_id: line?.distributor?.id ?? "", installed_on: line?.installed_on ?? "" };
}

function productField(client: ClientPage): FormField {
  const current = lineOf(client)?.product_id;
  const choices = products.value.filter((product) => product.is_supported)
    .map((product) => ({ value: product.id, label: product.name.trim() || product.code }));
  // The product of the line stays chosen when it cannot be chosen any more.
  if (current && !choices.some((one) => one.value === current)) choices.push({ value: current, label: productName(client, current) });
  const none = !productsFailed.value && products.value.length > 0 && choices.length === 0;
  return { key: "product_id", label: t("client.product"), kind: "select", required: true, wide: true,
    options: [{ value: "", label: t("client.chooseProduct") }, ...choices],
    hint: productsFailed.value ? t("client.productsFailed") : none ? t("client.noneSupported") : undefined };
}

function groups(client: ClientPage, typed: Typed): FieldGroup[] {
  const fields: FormField[] = [];
  if (client.sites.length > 1) {
    fields.push({ key: "site_id", label: t("client.site"), kind: "select", required: true, wide: true,
      options: client.sites.map((site) => ({ value: site.id, label: site.name })) });
  }
  fields.push(
    productField(client),
    { key: "bought", label: t("client.boughtThrough"), kind: "segments", wide: true,
      options: (["distributor", "direct", "not_set"] as const).map((value) => ({ value, label: boughtText(value) })) },
  );
  if (typed.bought === "distributor") {
    fields.push({ key: "distributor_id", label: t("client.distributor"), kind: "custom", required: true, wide: true,
      savedText: (id) => sellerOf(client, id)?.name ?? "" });
  }
  fields.push({ key: "installed_on", label: t("client.installedOn"), kind: "date", wide: true, hint: t("client.installedHint"),
    savedText: dateText });
  return [{ fields }];
}

async function loadProducts(): Promise<void> {
  const answer = await api.GET("/api/products").catch(() => null);
  if (answer?.data) products.value = answer.data.products;
  productsFailed.value = !answer?.data;
}

function pick(take: (id: string) => void, productId: string): void {
  picking.value = { product: productName(props.client, productId), take };
  picker.value?.open();
}

function took(seller: { id: string } & Seller): void {
  sellers.value = { ...sellers.value, [seller.id]: { name: seller.name, city: seller.city } };
  picking.value.take(seller.id);
}

/** With `lineId`: edit it. Else add one, at `siteId` when the client has several. */
function open(siteId?: string, lineId?: string): void {
  adding.value = !lineId;
  atSite.value = siteId ?? props.client.sites[0]?.id ?? "";
  target.value = lineId ?? crypto.randomUUID();
  void loadProducts();
  void form.value?.open();
}

function saved({ replaced }: Saved): void {
  const line = lineOf(props.client);
  if (adding.value) {
    emit("said", { title: t("client.productAdded"), text: line?.distributor
      ? t("client.alsoUnder", { name: props.client.name, distributor: line.distributor.name }) : undefined });
  } else {
    emit("said", { title: t("client.productSaved"), text: replaced ? t("client.replaced", { name: replaced }) : undefined });
  }
}

defineExpose({ open });
</script>

<template>
  <EditForm
    ref="form"
    name="product-line-form"
    icon="box"
    :client="client"
    :title="t(adding ? 'client.addProduct' : 'client.editProduct')"
    :text="text"
    :save-text="t(adding ? 'client.addProduct' : 'client.save')"
    :groups="groups"
    :saving="saving"
    @saved="saved"
  >
    <template #custom="{ value, set, typed, inputId }">
      <div
        v-if="value"
        class="flex flex-wrap items-center gap-3 rounded-lg border border-fv-line p-3"
        data-testid="chosen-distributor"
      >
        <ClientInitials
          :id="value"
          :name="sellerOf(client, value)?.name ?? ''"
        />
        <span class="min-w-0 flex-1">
          <bdi class="block truncate font-semibold text-ink-strong">{{ sellerOf(client, value)?.name }}</bdi>
          <span class="block text-sm text-ink-muted">{{ [t("client.distributor"), sellerOf(client, value)?.city].filter(Boolean).join(" · ") }}</span>
        </span>
        <button
          :id="inputId"
          type="button"
          class="btn btn-link"
          @click="pick(set, typed.product_id ?? '')"
        >
          {{ t("clientSearch.change") }}
        </button>
      </div>
      <button
        v-else
        :id="inputId"
        type="button"
        class="btn btn-outline"
        @click="pick(set, typed.product_id ?? '')"
      >
        {{ t("client.chooseDistributor") }}
      </button>
    </template>
  </EditForm>
  <DistributorPicker
    ref="picker"
    :client="client.id"
    :text="[picking.product, client.name].filter(Boolean).join(' · ')"
    @choose="took"
  />
</template>
