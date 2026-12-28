<script setup lang="ts">
// "Archive X?" for the client, a site, a contact or a product line.
import { ref } from "vue";

import { t } from "@/i18n";
import AppDialog from "@/shared/AppDialog.vue";
import NotSaved from "@/shared/conflict/NotSaved.vue";
import SaveButton from "@/shared/signin/SaveButton.vue";

defineProps<{ title?: string; name: string; text: string; body: string; button: string; busy: boolean; problem: string }>();
defineEmits<{ archive: [] }>();

const dialog = ref<InstanceType<typeof AppDialog> | null>(null);
defineExpose({ open: () => dialog.value?.open(), close: () => dialog.value?.close() });
</script>

<template>
  <AppDialog
    ref="dialog"
    icon="warning"
    :title="title ?? t('client.archiveTitle', { name })"
    :text="text"
  >
    <NotSaved
      v-if="problem"
      class="mb-4"
      :title="t('client.notSaved')"
      :text="problem"
    />
    <p>{{ body }}</p>
    <template #buttons>
      <button
        type="button"
        class="btn btn-quiet"
        @click="dialog?.close()"
      >
        {{ t("client.cancel") }}
      </button>
      <SaveButton
        primary
        :disabled="busy"
        @click="$emit('archive')"
      >
        {{ button }}
      </SaveButton>
    </template>
  </AppDialog>
</template>
