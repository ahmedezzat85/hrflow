<script setup lang="ts">
// The signed-out screens (round 0): SignedOutApps, SignedOutAll and SignOutPartial. Shown in the page after
// sign-out, so the browser does not sign in again by itself.
import { computed } from "vue";

import { t } from "@/i18n";

import { signInAddress, type SignedOut } from "./session";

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
      <span class="grid size-12 place-items-center rounded-xl bg-fv-hero-tile text-sm font-bold">HF</span>
      <p class="mt-5 text-2xl font-bold">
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
        class="w-[22rem] max-w-full rounded-xl border border-border bg-surface px-5 py-6 text-center shadow-sm"
      >
        <h1 class="text-lg font-semibold text-ink-strong">
          {{ copy.title }}
        </h1>
        <p class="mt-3 text-text">
          {{ copy.text }}
        </p>
        <div class="mt-4 flex justify-center gap-2">
          <a
            :href="primary"
            class="rounded-lg bg-accent px-4 py-2 font-semibold text-on-accent hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >{{ copy.action }}</a>
          <a
            v-if="kind === 'apps' && hrflowUrl"
            :href="hrflowUrl"
            class="rounded-lg border border-border px-4 py-2 font-semibold text-ink-strong hover:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-accent"
          >{{ t("signOut.goHome") }}</a>
        </div>
        <p
          v-if="copy.note"
          class="mt-3 text-sm text-text-muted"
        >
          {{ copy.note }}
        </p>
      </section>
    </main>
  </div>
</template>
