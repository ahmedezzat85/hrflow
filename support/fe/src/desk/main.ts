// The Support Desk app (base /desk/).
import { mountApp } from "@/shared/mount";

import SettingsPage from "./SettingsPage.vue";

mountApp("desk", { "desk-settings": SettingsPage });
