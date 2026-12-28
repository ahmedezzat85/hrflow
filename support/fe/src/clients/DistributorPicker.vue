<script setup lang="ts">
// "Bought through": the search box of clients in a window of its own, over the product form (CLI-6). A distributor is a
// client record like any other, so every client can be chosen, and a new one added by its name.
import { ref } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";

import type { ClientPage } from "./client";
import ClientSearchBox from "./ClientSearchBox.vue";

defineProps<{ text: string; client: string }>(); // `client`: not offered among those opened last
const emit = defineEmits<{ choose: [seller: { id: string; name: string; city: string | null }] }>();

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
const typed = ref("");
const archived = ref(""); // the name of a similar client that cannot be chosen

function choose(seller: { id: string; name: string; city?: string | null; archived?: boolean }): void {
  if (seller.archived) {
    archived.value = seller.name;
    return;
  }
  emit("choose", { id: seller.id, name: seller.name, city: seller.city ?? null });
  dialog.value?.close();
}

/** A repeated "Add", and someone archived it in between: it is not chosen. */
const added = (page: ClientPage) => choose({ ...page, archived: page.archived_at !== null });

function open(): void {
  typed.value = "";
  archived.value = "";
  void dialog.value?.open();
}

defineExpose({ open });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="distributors"
    :title="t('client.boughtThrough')"
    :text="text"
  >
    <div data-testid="distributor-picker">
      <ClientSearchBox
        v-model="typed"
        focus
        can-add
        :label="t('client.distributor')"
        :skip="client"
        @added="added"
        @choose="choose"
      />
      <p
        v-if="archived"
        role="alert"
        class="mt-2 text-sm text-text"
      >
        {{ t("clientSearch.isArchived", { name: archived }) }}
      </p>
    </div>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("client.back") }}
      </button>
    </template>
  </AppDialog>
</template>
