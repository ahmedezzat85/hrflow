// Starts one of the two apps. Both share this set-up: the shell, router, Pinia store, styles and screen text.
// Each menu item is a route. SCREENS holds the screens that both apps can open, and an app passes its own ones, by
// route name. The others show PlannedPage.
import { createPinia } from "pinia";
import { createApp, type Component } from "vue";
import { createRouter, createWebHistory } from "vue-router";

import "@/styles/main.css";

import ClientsView from "@/clients/ClientsView.vue";
import ClientView from "@/clients/ClientView.vue";
import DistributorsView from "@/clients/DistributorsView.vue";
import DistributorView from "@/clients/DistributorView.vue";

import AppShell from "./AppShell.vue";
import { MENUS, PAGES, type AppId } from "./nav";
import NotFoundView from "./NotFoundView.vue";
import PlannedPage from "./PlannedPage.vue";
import { startTheme } from "./theme";

const SCREENS: Record<string, Component> = {
  "contracts-clients": ClientsView,
  "contracts-client": ClientView,
  "desk-client": ClientView,
  "contracts-distributors": DistributorsView,
  "contracts-distributor": DistributorView,
};

export function mountApp(app: AppId, screens: Record<string, Component> = {}): void {
  startTheme();
  const router = createRouter({
    history: createWebHistory(`/${app}/`),
    routes: [
      ...[...MENUS[app], ...PAGES[app]].map((item) => ({
        path: `/${item.path}`,
        name: item.name,
        component: screens[item.name] ?? SCREENS[item.name] ?? PlannedPage,
      })),
      { path: "/:pathMatch(.*)*", name: "not-found", component: NotFoundView },
    ],
  });
  createApp(AppShell, { app }).use(createPinia()).use(router).mount("#app");
}
