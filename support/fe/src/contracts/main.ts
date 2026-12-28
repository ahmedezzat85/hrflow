// The Contracts app (base /contracts/).
import { mountApp } from "@/shared/mount";

import SettingsPage from "./SettingsPage.vue";

mountApp("contracts", { "contracts-settings": SettingsPage });
