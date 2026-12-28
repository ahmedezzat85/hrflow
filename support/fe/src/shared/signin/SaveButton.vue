<script setup lang="ts">
// A button that saves something. Every screen uses it for such buttons ("Start session", "Wait", "Resolve", ...):
// while sign-in is unavailable it is switched off and says why (SIGN-3c). Buttons that only copy or show stay on.
import { computed } from "vue";

import { t } from "@/i18n";

import { useSession } from "../session";

const props = withDefaults(defineProps<{ primary?: boolean; link?: boolean; disabled?: boolean; type?: "button" | "submit" }>(), {
  primary: false,
  link: false,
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
    :class="[
      'rounded-lg font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50',
      link ? 'text-accent-text underline' : primary ? 'px-4 py-2 bg-accent text-on-accent hover:enabled:underline' : 'px-4 py-2 border border-border bg-surface text-ink-strong hover:enabled:bg-bg-subtle',
    ]"
    @click="$emit('click', $event)"
  >
    <slot />
  </button>
</template>
