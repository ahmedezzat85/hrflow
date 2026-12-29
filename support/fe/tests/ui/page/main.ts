// Test-only page (SIGN-3c browser tests): the real Support Desk shell with one extra page that has a form, so the
// tests can type text and press buttons that save. Built only with SUPPORT_UI_TEST_PAGE=1 (npm run build:ui-test,
// into dist-ui-test/); never part of the normal build, the image or any served page.
import { createPinia } from "pinia";
import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";

import "@/styles/main.css";

import AppShell from "@/shared/AppShell.vue";
import { MENUS } from "@/shared/nav";
import PlannedPage from "@/shared/PlannedPage.vue";
import { startTheme } from "@/shared/theme";

import ContractFormPage from "./ContractFormPage.vue";
import FormPage from "./FormPage.vue";
import PickerPage from "./PickerPage.vue";

startTheme();
const router = createRouter({
  history: createWebHistory("/ui-test/"),
  routes: [
    ...MENUS.desk.map((item) => ({ path: `/${item.path}`, name: item.name, component: PlannedPage })),
    { path: "/form", name: "ui-test-form", component: FormPage },
    { path: "/picker", name: "ui-test-picker", component: PickerPage },
    { path: "/contract", name: "ui-test-contract", component: ContractFormPage },
  ],
});
createApp(AppShell, { app: "desk" }).use(createPinia()).use(router).mount("#app");
