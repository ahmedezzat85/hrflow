<script setup lang="ts">
// Sign-in unavailable and sign-in is back (round 0, approved with one change: buttons that save are switched off
// while sign-in is unavailable, see SaveButton.vue). Shown above the page, which stays as it is with what was typed.
import { t } from "@/i18n";

import AppIcon from "../AppIcon.vue";
import { useSession } from "../session";

const session = useSession();
</script>

<template>
  <div
    v-if="session.signIn === 'unavailable'"
    id="sign-in-down"
    role="alert"
    data-sign-in="unavailable"
    class="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-warning-border bg-warning-bg px-4 py-3"
  >
    <span class="text-warning-text"><AppIcon
      name="warning"
      class="size-5"
    /></span>
    <div class="min-w-0 flex-1">
      <p class="font-semibold text-ink-strong">
        {{ t("signIn.downTitle") }}
      </p>
      <p class="text-sm text-text">
        {{ t("signIn.downText") }}
      </p>
    </div>
    <button
      type="button"
      class="btn btn-outline"
      :disabled="session.checking"
      @click="session.check()"
    >
      {{ session.checking ? t("signIn.checking") : t("signIn.retry") }}
    </button>
  </div>
  <div
    v-else-if="session.signIn === 'back'"
    role="status"
    data-sign-in="back"
    class="mb-4 flex items-center gap-3 rounded-xl border border-success bg-success-soft px-4 py-3"
  >
    <span class="tile bg-surface text-success"><AppIcon name="check" /></span>
    <div class="min-w-0 flex-1">
      <p class="font-semibold text-success">
        {{ t("signIn.backTitle") }}
      </p>
      <p class="text-sm text-text">
        {{ t("signIn.backText") }}
      </p>
    </div>
  </div>
</template>
