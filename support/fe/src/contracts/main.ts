import AppRoot from "@/shared/AppRoot.vue";
import { mountApp } from "@/shared/mount";

import HomeView from "./HomeView.vue";

mountApp(AppRoot, "/contracts/", [{ path: "/", name: "contracts-home", component: HomeView }]);
