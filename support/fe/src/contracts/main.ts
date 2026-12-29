// The Contracts app (base /contracts/).
import { mountApp } from "@/shared/mount";

import ContractsView from "./ContractsView.vue";
import ContractView from "./ContractView.vue";
import ImportPage from "./import/ImportPage.vue";
import SettingsPage from "./SettingsPage.vue";
import WaitingView from "./WaitingView.vue";

mountApp("contracts", {
  "contracts-list": ContractsView,
  "contracts-contract": ContractView,
  "contracts-import": ImportPage,
  "contracts-settings": SettingsPage,
  "contracts-waiting": WaitingView
});
