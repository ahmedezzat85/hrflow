// Starts one of the two apps. Both share this set-up: the shell, router, Pinia store, styles and screen text.
// Each menu item is a route; its screen comes in later stories (PlannedPage until then).
import { createPinia } from "pinia";
import { createApp, type Component } from "vue";
import { createRouter, createWebHistory } from "vue-router";

import "@/styles/main.css";

import ClientsView from "@/clients/ClientsView.vue";
import ClientView from "@/clients/ClientView.vue";

import AppShell from "./AppShell.vue";
import { MENUS, PAGES, type AppId } from "./nav";
import NotFoundView from "./NotFoundView.vue";
import PlannedPage from "./PlannedPage.vue";
import { startTheme } from "./theme";

const SCREENS: Record<string, Component> = {
  "contracts-clients": ClientsView,
  "contracts-client": ClientView,
  "desk-client": ClientView,
};

export function mountApp(app: AppId): void {
  startTheme();
  const router = createRouter({
    history: createWebHistory(`/${app}/`),
    routes: [
      ...[...MENUS[app], ...PAGES[app]].map((item) => ({
        path: `/${item.path}`,
        name: item.name,
        component: SCREENS[item.name] ?? PlannedPage,
      })),
      { path: "/:pathMatch(.*)*", name: "not-found", component: NotFoundView },
    ],
  });
  createApp(AppShell, { app }).use(createPinia()).use(router).mount("#app");
}
