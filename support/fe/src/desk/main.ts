// The Support Desk app (base /desk/).
import { mountApp } from "@/shared/mount";
import SitesList from "@/systems/SitesList.vue";

import SettingsPage from "./SettingsPage.vue";

mountApp("desk", { "desk-settings": SettingsPage, "desk-sites": SitesList });
