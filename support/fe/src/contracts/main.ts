// The Contracts app (base /contracts/).
import { mountApp } from "@/shared/mount";

import ContractsView from "./ContractsView.vue";
import SettingsPage from "./SettingsPage.vue";

mountApp("contracts", { "contracts-list": ContractsView, "contracts-settings": SettingsPage });
