<script setup lang="ts">
// Under a field that someone else changed: what they saved. `by` is empty when the name is not known, `value`
// when they cleared the field.
import { computed } from "vue";

import { t } from "@/i18n";

const props = defineProps<{ by?: string | null; value?: string | null }>();
const shown = computed(() => props.value?.trim() || t("conflict.empty"));
</script>

<template>
  <p
    data-saved-value
    class="mt-1 rounded bg-fv-area-orange-bg px-2 py-1 text-sm text-text wrap-anywhere"
  >
    {{ by ? t("conflict.value", { name: by, value: shown }) : t("conflict.valueUnknown", { value: shown }) }}
  </p>
</template>
