<script setup lang="ts">
// "You are signed out" (round 0, accepted): the session ended while the page was open. "Sign in" signs in again
// through HRFlow and comes back to the same page.
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

import { t } from "@/i18n";

import { signInAddress } from "../session";
import AppLogo from "../AppLogo.vue";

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
    class="flex min-h-screen"
    data-state="signed-out"
  >
    <aside class="hidden w-1/2 flex-col justify-center gap-4 bg-brand px-16 text-fv-on-brand bg-(image:--brand-gradient) md:flex">
      <span class="grid size-12 place-items-center rounded-xl bg-fv-hero-tile"><AppLogo class="size-7" /></span>
      <p class="font-head text-2xl font-bold">
        {{ t("signIn.brandName") }}
      </p>
      <p>{{ t("signIn.brandLine") }}</p>
    </aside>
    <main class="flex flex-1 items-center justify-center p-6">
      <section class="flex max-w-sm flex-col items-center gap-3 card px-6 py-5 text-center">
        <h1 class="text-lg">
          {{ t("signIn.signedOutTitle") }}
        </h1>
        <p class="text-text">
          {{ parts[0] }}<strong class="text-ink-strong">{{ page }}</strong>{{ parts[1] }}
        </p>
        <a
          :href="href"
          class="btn btn-fill"
        >{{ t("signIn.signInButton") }}</a>
        <p class="text-sm text-ink-muted">
          {{ t("signIn.onceForAll") }}
        </p>
      </section>
    </main>
  </div>
</template>
