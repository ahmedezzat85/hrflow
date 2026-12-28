<script setup lang="ts">
// The signed-out screens (round 0): SignedOutApps, SignedOutAll and SignOutPartial. Shown in the page after
// sign-out, so the browser does not sign in again by itself.
import { computed } from "vue";

import { t } from "@/i18n";

import { signInAddress, type SignedOut } from "./session";
import AppLogo from "./AppLogo.vue";

const props = defineProps<{ kind: SignedOut; hrflowUrl: string | null }>();

const copy = computed(() => {
  if (props.kind === "everywhere") {
    return { title: t("signOut.everywhereTitle"), text: t("signOut.everywhereText"), action: t("signOut.signIn"),
      note: "" };
  }
  if (props.kind === "here_only") {
    return { title: t("signOut.partialTitle"), text: t("signOut.partialText"), action: t("signOut.tryAgain"),
      note: t("signOut.partialNote") };
  }
  return { title: t("signOut.appsTitle"), text: t("signOut.appsText"), action: t("signOut.openAgain"),
    note: t("signOut.appsNote") };
});
const primary = computed(() => signInAddress());
</script>

<template>
  <div class="flex min-h-screen">
    <aside
      class="flex w-1/2 flex-col justify-center bg-brand bg-[image:var(--brand-gradient)] px-14 text-fv-on-brand max-md:hidden"
      aria-hidden="true"
    >
      <span class="grid size-12 place-items-center rounded-xl bg-fv-hero-tile"><AppLogo class="size-7" /></span>
      <p class="mt-5 font-head text-2xl font-bold">
        HRFlow
      </p>
      <p class="mt-5">
        {{ t("signOut.brand") }}
      </p>
    </aside>
    <main
      id="main"
      class="flex flex-1 items-center justify-center p-6"
    >
      <section
        role="status"
        :data-signed-out="kind"
        class="w-[22rem] max-w-full card px-5 py-6 text-center"
      >
        <h1 class="text-lg">
          {{ copy.title }}
        </h1>
        <p class="mt-3 text-text">
          {{ copy.text }}
        </p>
        <div class="mt-4 flex justify-center gap-2">
          <a
            :href="primary"
            class="btn btn-fill"
          >{{ copy.action }}</a>
          <a
            v-if="kind === 'apps' && hrflowUrl"
            :href="hrflowUrl"
            class="btn btn-outline"
          >{{ t("signOut.goHome") }}</a>
        </div>
        <p
          v-if="copy.note"
          class="mt-3 text-sm text-ink-muted"
        >
          {{ copy.note }}
        </p>
      </section>
    </main>
  </div>
</template>
