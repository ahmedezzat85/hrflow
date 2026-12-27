import AppRoot from "@/shared/AppRoot.vue";
import { mountApp } from "@/shared/mount";

import HomeView from "./HomeView.vue";

mountApp(AppRoot, "/desk/", [{ path: "/", name: "desk-home", component: HomeView }]);
