<script setup lang="ts">
// The bell in the top bar (TKT-7): how many notices are unread. It asks again while the screen is looked at.
import { onBeforeUnmount, onMounted } from "vue";
import { RouterLink } from "vue-router";

import { t } from "@/i18n";
import AppIcon from "@/shared/AppIcon.vue";

import { countAgain, REFRESH_MS, unread } from "./notices";

let timer: ReturnType<typeof setInterval> | undefined;
const again = (): void => {
  if (document.visibilityState === "visible") void countAgain();
};

onMounted(() => {
  document.addEventListener("visibilitychange", again);
  timer = setInterval(again, REFRESH_MS);
  void countAgain();
});
onBeforeUnmount(() => {
  clearInterval(timer);
  document.removeEventListener("visibilitychange", again);
  unread.value = 0;
});
</script>

<template>
  <RouterLink
    class="btn-icon relative shrink-0"
    :to="{ name: 'desk-notices' }"
    :aria-label="unread ? t('notices.bellUnread', { count: String(unread) }) : t('notices.page')"
    data-testid="notice-bell"
  >
    <AppIcon name="bell" />
    <span
      v-if="unread"
      class="absolute -top-1.5 -right-1.5 min-w-4.5 rounded-full bg-danger px-1 text-center text-xs font-semibold text-surface"
      aria-hidden="true"
      data-testid="notice-count"
    >{{ unread > 99 ? "99+" : unread }}</span>
  </RouterLink>
</template>
