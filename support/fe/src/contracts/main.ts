// The Contracts app (base /contracts/).
import { mountApp } from "@/shared/mount";

import ContractsView from "./ContractsView.vue";
import ContractView from "./ContractView.vue";
import SettingsPage from "./SettingsPage.vue";

mountApp("contracts", {
  "contracts-list": ContractsView,
  "contracts-contract": ContractView,
  "contracts-settings": SettingsPage
});
