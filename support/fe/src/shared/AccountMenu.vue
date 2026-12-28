<script setup lang="ts">
// The account menu (round 0, approved): who is signed in, light and dark, and the two sign-out entries (SIGN-4b).
// "Sign out" ends the session for Contracts and Support Desk; "Sign out everywhere" asks first.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

import { t } from "@/i18n";

import AppIcon from "./AppIcon.vue";
import { initials } from "./nav";
import { useSession } from "./session";
import SignOutAllDialog from "./SignOutAllDialog.vue";
import { setTheme, theme, type Theme } from "./theme";

const props = defineProps<{ name: string }>();

const open = ref(false);
const root = ref<HTMLElement | null>(null);
const button = ref<HTMLButtonElement | null>(null);
const panel = ref<HTMLElement | null>(null);
const short = computed(() => initials(props.name));
const session = useSession();
const confirmAll = ref<InstanceType<typeof SignOutAllDialog> | null>(null);
const asking = ref(false);

async function toggle(): Promise<void> {
  open.value = !open.value;
  if (open.value) {
    await nextTick();
    panel.value?.querySelector<HTMLElement>("button:not([disabled])")?.focus();
  }
}

function close(returnFocus: boolean): void {
  if (!open.value) return;
  open.value = false;
  if (returnFocus) button.value?.focus();
}

async function signOut(): Promise<void> {
  await session.signOut(false);
}

function askEverywhere(): void {
  close(false);
  session.signOutFailed = false;
  asking.value = true;
  confirmAll.value?.open();
}

async function everywhere(): Promise<void> {
  await session.signOut(true);
  if (session.status === "signed-out") asking.value = false;
}

function onDialogClosed(): void {
  asking.value = false;
  button.value?.focus();
}

function choose(value: Theme): void {
  setTheme(value);
}

function onKey(event: KeyboardEvent): void {
  if (event.key === "Escape" && open.value) {
    event.stopPropagation();
    close(true);
  }
}

function onPointer(event: PointerEvent): void {
  if (open.value && root.value && !root.value.contains(event.target as Node)) close(false);
}

function onFocusOut(event: FocusEvent): void {
  const next = event.relatedTarget as Node | null;
  if (next && root.value && !root.value.contains(next)) close(false);
}

onMounted(() => document.addEventListener("pointerdown", onPointer));
onBeforeUnmount(() => document.removeEventListener("pointerdown", onPointer));
</script>

<template>
  <div
    ref="root"
    class="relative"
    @keydown="onKey"
    @focusout="onFocusOut"
  >
    <!-- Looks as HRFlow's account menu: the round initials, then a narrow panel. -->
    <button
      ref="button"
      type="button"
      class="grid size-8 place-items-center rounded-full border border-transparent hover:border-fv-line hover:bg-bg-subtle aria-expanded:border-fv-line aria-expanded:bg-bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent max-md:size-11"
      :aria-label="t('account.label', { name })"
      :aria-expanded="open ? 'true' : 'false'"
      aria-controls="account-menu"
      data-testid="account-button"
      @click="toggle"
    >
      <span class="grid size-[1.875rem] place-items-center rounded-full border border-fv-outline bg-brand-tint text-xs font-semibold text-brand-ink">{{ short }}</span>
    </button>
    <div
      v-show="open"
      id="account-menu"
      ref="panel"
      role="region"
      :aria-label="t('account.label', { name })"
      class="absolute right-0 top-10 z-50 w-66 max-w-[calc(100vw-1.5rem)] card p-2 shadow-menu max-md:top-12"
    >
      <div class="flex items-center gap-3 p-2">
        <span
          aria-hidden="true"
          class="grid size-10 shrink-0 place-items-center rounded-full border border-fv-outline bg-brand-tint text-sm font-semibold text-brand-ink"
        >{{ short }}</span>
        <p
          class="min-w-0 truncate text-md font-semibold text-text"
          data-testid="person-name"
        >
          {{ name }}
        </p>
      </div>
      <div class="my-1.5 h-px bg-fv-line" />
      <div class="flex items-center justify-between gap-2.5 px-2 py-1.5">
        <span
          id="appearance-label"
          class="text-sm text-ink-muted"
        >{{ t("account.appearance") }}</span>
        <span
          role="group"
          aria-labelledby="appearance-label"
          class="inline-flex gap-0.5 rounded-full border border-fv-line bg-bg-subtle p-0.5"
        >
          <button
            v-for="choice in (['light', 'dark'] as const)"
            :key="choice"
            type="button"
            :aria-pressed="theme === choice ? 'true' : 'false'"
            :data-theme-choice="choice"
            :class="[
              'flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium max-md:min-h-11 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent',
              theme === choice ? 'bg-accent-soft text-accent-text' : 'text-ink-muted',
            ]"
            @click="choose(choice)"
          >
            <AppIcon :name="choice === 'light' ? 'sun' : 'moon'" />
            {{ t(choice === "light" ? "account.light" : "account.dark") }}
          </button>
        </span>
      </div>
      <div class="my-1.5 h-px bg-fv-line" />
      <button
        type="button"
        data-sign-out="here"
        class="flex min-h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-md font-medium text-danger live-hover:bg-danger-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
        :title="t('account.signOutHint')"
        :disabled="session.signingOut"
        @click="signOut"
      >
        <AppIcon name="signOut" />
        {{ t("account.signOut") }}
      </button>
      <button
        type="button"
        data-sign-out="everywhere"
        aria-haspopup="dialog"
        class="flex min-h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-md font-medium text-danger live-hover:bg-danger-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
        :title="t('account.signOutAllHint')"
        :disabled="session.signingOut"
        @click="askEverywhere"
      >
        <AppIcon name="devices" />
        {{ t("account.signOutAll") }}
      </button>
      <p
        v-if="session.signOutFailed && !asking"
        role="alert"
        class="px-2.5 pb-2 text-sm text-danger"
      >
        {{ t("account.signOutFailed") }}
      </p>
    </div>
    <SignOutAllDialog
      ref="confirmAll"
      :busy="session.signingOut"
      :failed="session.signOutFailed && asking"
      @confirm="everywhere"
      @closed="onDialogClosed"
    />
  </div>
</template>
