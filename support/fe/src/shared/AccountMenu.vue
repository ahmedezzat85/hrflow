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
    <button
      ref="button"
      type="button"
      class="grid size-10 place-items-center rounded-xl bg-accent-soft text-sm font-bold text-accent-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      :aria-label="t('account.label', { name })"
      :aria-expanded="open ? 'true' : 'false'"
      aria-controls="account-menu"
      data-testid="account-button"
      @click="toggle"
    >
      {{ short }}
    </button>
    <div
      v-show="open"
      id="account-menu"
      ref="panel"
      role="region"
      :aria-label="t('account.label', { name })"
      class="absolute right-0 top-12 z-50 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-border bg-surface shadow-lg"
    >
      <div class="flex items-center gap-3 border-b border-border p-4">
        <span
          aria-hidden="true"
          class="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-sm font-bold text-accent-text"
        >{{ short }}</span>
        <p class="min-w-0 truncate font-semibold text-ink-strong">
          {{ name }}
        </p>
      </div>
      <div
        role="group"
        :aria-label="t('account.appearance')"
        class="flex items-center justify-between gap-2 border-b border-border px-4 py-3"
      >
        <span class="text-text">{{ t("account.appearance") }}</span>
        <span class="flex rounded-lg bg-bg-subtle p-0.5">
          <button
            v-for="choice in (['light', 'dark'] as const)"
            :key="choice"
            type="button"
            :aria-pressed="theme === choice ? 'true' : 'false'"
            :data-theme-choice="choice"
            :class="[
              'flex items-center gap-1.5 rounded-md px-3 py-1 text-sm focus-visible:outline-2 focus-visible:outline-accent',
              theme === choice ? 'bg-surface font-semibold text-ink-strong shadow-sm' : 'text-text-muted',
            ]"
            @click="choose(choice)"
          >
            <AppIcon :name="choice === 'light' ? 'sun' : 'moon'" />
            {{ t(choice === "light" ? "account.light" : "account.dark") }}
          </button>
        </span>
      </div>
      <div class="py-1">
        <button
          type="button"
          data-sign-out="here"
          class="flex w-full items-start gap-3 px-4 py-2.5 text-left text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
          :disabled="session.signingOut"
          @click="signOut"
        >
          <AppIcon
            name="signOut"
            class="mt-0.5"
          />
          <span class="flex flex-col">
            <span class="font-semibold text-ink-strong">{{ t("account.signOut") }}</span>
            <span class="text-sm text-text-muted">{{ t("account.signOutHint") }}</span>
          </span>
        </button>
        <button
          type="button"
          data-sign-out="everywhere"
          aria-haspopup="dialog"
          class="flex w-full items-start gap-3 px-4 py-2.5 text-left text-text hover:bg-bg-subtle focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent disabled:opacity-60"
          :disabled="session.signingOut"
          @click="askEverywhere"
        >
          <AppIcon
            name="devices"
            class="mt-0.5"
          />
          <span class="flex flex-col">
            <span class="font-semibold text-ink-strong">{{ t("account.signOutAll") }}</span>
            <span class="text-sm text-text-muted">{{ t("account.signOutAllHint") }}</span>
          </span>
        </button>
        <p
          v-if="session.signOutFailed && !asking"
          role="alert"
          class="px-4 pb-2 text-sm text-danger"
        >
          {{ t("account.signOutFailed") }}
        </p>
      </div>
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
