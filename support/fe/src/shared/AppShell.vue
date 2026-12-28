<script setup lang="ts">
// The frame both apps share (SIGN-6b, round 0): the strip of apps, the app's menu, the top bar with the account
// menu, and the page. What is shown follows the person's permissions; the backend still checks every request.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterView, useRoute } from "vue-router";

import FindClient from "@/clients/FindClient.vue";
import { t } from "@/i18n";

import AccountMenu from "./AccountMenu.vue";
import AppIcon from "./AppIcon.vue";
import AppStrip from "./AppStrip.vue";
import { APP_RULES, MENUS, PAGES, appHome, menuFor, stripEntries, type AppId, type MenuItem } from "./nav";
import { useSession } from "./session";
import SideMenu from "./SideMenu.vue";
import SignedOutScreen from "./signin/SignedOutScreen.vue";
import SignInBanner from "./signin/SignInBanner.vue";
import SignedOutView from "./SignedOutView.vue";
import ErrorState from "./states/ErrorState.vue";
import LoadingState from "./states/LoadingState.vue";
import NoAccessState from "./states/NoAccessState.vue";

const props = defineProps<{ app: AppId }>();

const session = useSession();
const route = useRoute();

const COLLAPSED_KEY = "support-menu-collapsed";
const collapsed = ref(readCollapsed());
const drawerOpen = ref(false);
const burger = ref<HTMLButtonElement | null>(null);
const drawer = ref<HTMLElement | null>(null);

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === "true";
  } catch {
    return false;
  }
}

function toggleCollapsed(): void {
  collapsed.value = !collapsed.value;
  try {
    window.localStorage.setItem(COLLAPSED_KEY, String(collapsed.value));
  } catch {
    // Storage may be refused; the menu still folds for this page.
  }
}

const perms = computed(() => session.person?.permissions ?? new Set<string>());
const appTitle = computed(() => t(props.app === "contracts" ? "contracts.title" : "desk.title"));
const strip = computed(() =>
  stripEntries(perms.value, session.person?.hrflowAreas ?? [], session.person?.hrflowUrl ?? null),
);
const items = computed(() => menuFor(props.app, perms.value));
const mayOpenApp = computed(() => APP_RULES[props.app](perms.value));
const page = computed<MenuItem | undefined>(() =>
  [...MENUS[props.app], ...PAGES[props.app]].find((i) => i.name === route.name),
);
const mayOpenPage = computed(() => !page.value || page.value.rule(perms.value));
const pageTitle = computed(() => (page.value ? t(page.value.labelKey) : t("common.notFound")));
const homeHref = computed(() => {
  if (mayOpenApp.value) return appHome(props.app, perms.value);
  const other = strip.value.find((e) => !e.external && e.id !== props.app);
  return other?.href ?? null;
});

watch([pageTitle, appTitle], () => (document.title = `${pageTitle.value} · ${appTitle.value}`), { immediate: true });

async function openDrawer(): Promise<void> {
  drawerOpen.value = true;
  await nextTick();
  drawer.value?.querySelector<HTMLElement>("a, button")?.focus();
}

function closeDrawer(returnFocus = true): void {
  if (!drawerOpen.value) return;
  drawerOpen.value = false;
  if (returnFocus) void nextTick(() => burger.value?.focus());
}

function onKey(event: KeyboardEvent): void {
  if (event.key === "Escape" && drawerOpen.value) closeDrawer();
}

watch(
  () => route.fullPath,
  () => {
    closeDrawer(false);
    session.pageChanged();
  },
);

// The drawer exists only below md (Tailwind's 48rem). When the screen grows past it, the drawer is closed, so
// the page is not left inert behind a menu that is no longer a drawer.
const desktop = window.matchMedia?.("(min-width: 48rem)");
function onDesktop(event: MediaQueryListEvent | MediaQueryList): void {
  if (event.matches) closeDrawer(false);
}

// Back on a tab left open: ask again (a background refresh), so an ended or unavailable sign-in shows at once.
function onVisible(): void {
  if (document.visibilityState === "visible" && session.status === "ready") void session.check();
}

onMounted(() => {
  void session.load();
  desktop?.addEventListener("change", onDesktop);
  document.addEventListener("visibilitychange", onVisible);
});
onBeforeUnmount(() => {
  desktop?.removeEventListener("change", onDesktop);
  document.removeEventListener("visibilitychange", onVisible);
});
</script>

<template>
  <div
    class="min-h-screen bg-bg text-text"
    @keydown="onKey"
  >
    <template v-if="session.status === 'ready' && session.person">
      <a
        href="#main"
        class="sr-only z-50 rounded-lg bg-surface px-3 py-2 font-semibold text-accent-text focus:not-sr-only focus:fixed focus:left-2 focus:top-2"
      >{{ t("menu.skip") }}</a>
      <div class="flex min-h-screen">
        <div
          v-if="drawerOpen"
          class="fixed inset-0 z-30 bg-fv-scrim md:hidden"
          aria-hidden="true"
          @click="closeDrawer()"
        />
        <div
          id="app-menu"
          ref="drawer"
          :class="[
            'z-40 h-screen md:sticky md:top-0 md:flex',
            drawerOpen ? 'fixed inset-y-0 left-0 flex' : 'hidden',
          ]"
          data-testid="menus"
        >
          <AppStrip
            :entries="strip"
            :current="app"
            :home-href="homeHref ?? `/${app}/`"
          />
          <SideMenu
            v-if="mayOpenApp"
            :app="app"
            :items="items"
            :collapsed="collapsed && !drawerOpen"
            :can-collapse="!drawerOpen"
            @toggle="toggleCollapsed"
          />
          <button
            v-if="drawerOpen"
            type="button"
            class="absolute right-2 top-2 grid size-9 place-items-center rounded-lg bg-surface text-text md:hidden"
            :aria-label="t('menu.closeLabel')"
            @click="closeDrawer()"
          >
            <AppIcon name="close" />
          </button>
        </div>
        <div
          class="flex min-w-0 flex-1 flex-col"
          :inert="drawerOpen || undefined"
        >
          <header class="sticky top-0 z-20 flex items-center gap-3 border-b border-border bg-surface px-4 py-3 md:px-6">
            <button
              ref="burger"
              type="button"
              class="flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 font-semibold md:hidden"
              :aria-label="t('menu.openLabel')"
              :aria-expanded="drawerOpen ? 'true' : 'false'"
              aria-controls="app-menu"
              data-testid="burger"
              @click="openDrawer"
            >
              <AppIcon name="menu" />{{ t("menu.open") }}
            </button>
            <span
              v-if="page"
              class="grid size-9 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent-text max-sm:hidden"
            >
              <AppIcon :name="page.icon" />
            </span>
            <h1 class="min-w-0 truncate text-lg font-bold text-ink-strong">
              {{ pageTitle }}
            </h1>
            <span class="text-sm text-text-muted max-sm:hidden">{{ appTitle }}</span>
            <span class="grow" />
            <FindClient v-if="app === 'desk' && mayOpenApp && perms.has('contracts.client.read')" />
            <span
              class="max-w-48 truncate text-right font-semibold text-ink-strong max-md:hidden"
              data-testid="person-name"
            >{{ session.person.name }}</span>
            <AccountMenu :name="session.person.name" />
          </header>
          <main
            id="main"
            tabindex="-1"
            class="flex-1 p-4 outline-none md:p-6"
          >
            <SignInBanner />
            <NoAccessState
              v-if="!mayOpenApp"
              :title="t('states.noAppTitle', { app: appTitle })"
              :home-href="homeHref"
            />
            <NoAccessState
              v-else-if="!mayOpenPage"
              :home-href="homeHref"
            />
            <RouterView v-else />
          </main>
        </div>
      </div>
    </template>
    <SignedOutView
      v-else-if="session.status === 'signed-out' && session.signedOut"
      :kind="session.signedOut"
      :hrflow-url="session.hrflowUrl"
    />
    <SignedOutScreen
      v-else-if="session.status === 'signed-out'"
      :page="page ? pageTitle : appTitle"
    />
    <main
      v-else-if="session.status === 'no-access'"
      class="p-6"
    >
      <h1 class="sr-only">
        {{ appTitle }}
      </h1>
      <NoAccessState
        :title="t('states.noAppTitle', { app: appTitle })"
        :text="t('signIn.noAppAccessText')"
      />
    </main>
    <main
      v-else-if="session.status === 'unavailable'"
      class="p-6"
    >
      <h1 class="sr-only">
        {{ appTitle }}
      </h1>
      <ErrorState
        data-state="sign-in-unavailable"
        :title="t('signIn.downPageTitle')"
        :text="t('signIn.downPageText')"
        @retry="session.load()"
      />
    </main>
    <main
      v-else-if="session.status === 'error'"
      class="p-6"
    >
      <h1 class="sr-only">
        {{ appTitle }}
      </h1>
      <ErrorState @retry="session.load()" />
    </main>
    <main
      v-else
      class="p-6"
    >
      <h1 class="sr-only">
        {{ appTitle }}
      </h1>
      <LoadingState />
    </main>
  </div>
</template>
