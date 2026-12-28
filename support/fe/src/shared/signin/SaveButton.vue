<script setup lang="ts">
// A button that saves something. Every screen uses it for such buttons ("Start session", "Wait", "Resolve", ...):
// while sign-in is unavailable it is switched off and says why (SIGN-3c). Buttons that only copy or show stay on.
import { computed } from "vue";

import { t } from "@/i18n";

import { useSession } from "../session";

const props = withDefaults(defineProps<{ primary?: boolean; link?: boolean; row?: boolean; disabled?: boolean; type?: "button" | "submit" }>(), {
  primary: false,
  link: false,
  row: false,
  disabled: false,
  type: "button",
});
defineEmits<{ click: [event: MouseEvent] }>();

const session = useSession();
const off = computed(() => props.disabled || session.savesBlocked);
</script>

<template>
  <button
    :type="type"
    :disabled="off"
    :title="session.savesBlocked ? t('signIn.savesOff') : undefined"
    :aria-describedby="session.savesBlocked ? 'sign-in-down' : undefined"
    :data-saves-off="session.savesBlocked ? 'true' : undefined"
    :class="link ? 'link disabled:cursor-not-allowed disabled:opacity-60' : ['btn', primary ? 'btn-fill' : 'btn-outline', { 'btn-row': row }]"
    @click="$emit('click', $event)"
  >
    <slot />
  </button>
</template>
