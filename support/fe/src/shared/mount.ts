// Starts one of the two apps. Both share this set-up: router, Pinia store, styles and screen text.
import { createPinia } from "pinia";
import { createApp, type Component } from "vue";
import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";

import "@/styles/main.css";

import NotFoundView from "./NotFoundView.vue";

export function mountApp(root: Component, base: string, routes: RouteRecordRaw[]): void {
  const router = createRouter({
    history: createWebHistory(base),
    routes: [...routes, { path: "/:pathMatch(.*)*", name: "not-found", component: NotFoundView }],
  });
  createApp(root).use(createPinia()).use(router).mount("#app");
}
