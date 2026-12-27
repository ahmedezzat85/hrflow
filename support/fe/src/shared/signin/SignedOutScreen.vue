<script setup lang="ts">
// "You are signed out" (round 0, accepted): the session ended while the page was open. "Sign in" signs in again
// through HRFlow and comes back to the same page.
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

import { t } from "@/i18n";

import { signInAddress } from "../session";

defineProps<{ page: string }>();

const MARK = "\u0000";
const parts = computed(() => t("signIn.signedOutText", { page: MARK }).split(MARK));
// From the route, so Back and Forward while signed out move the link with the page name.
const route = useRoute();
const base = useRouter().options.history.base;
const href = computed(() => signInAddress(base + route.fullPath.split("#")[0]));
</script>

<template>
  <div
    class="flex min-h-screen bg-bg"
    data-state="signed-out"
  >
    <aside class="hidden w-1/2 flex-col justify-center gap-4 bg-brand px-16 text-fv-on-brand bg-(image:--brand-gradient) md:flex">
      <span class="grid size-12 place-items-center rounded-xl bg-fv-hero-tile font-bold">{{ t("signIn.brandShort") }}</span>
      <p class="text-3xl font-bold">
        {{ t("signIn.brandName") }}
      </p>
      <p>{{ t("signIn.brandLine") }}</p>
    </aside>
    <main class="flex flex-1 items-center justify-center p-6">
      <section class="flex max-w-sm flex-col items-center gap-3 rounded-xl border border-border bg-surface px-6 py-5 text-center">
        <h1 class="text-lg font-bold text-ink-strong">
          {{ t("signIn.signedOutTitle") }}
        </h1>
        <p class="text-text">
          {{ parts[0] }}<strong class="text-ink-strong">{{ page }}</strong>{{ parts[1] }}
        </p>
        <a
          :href="href"
          class="rounded-lg bg-accent px-4 py-2 font-semibold text-on-accent hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >{{ t("signIn.signInButton") }}</a>
        <p class="text-sm text-text-muted">
          {{ t("signIn.onceForAll") }}
        </p>
      </section>
    </main>
  </div>
</template>
