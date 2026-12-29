// The Contracts app (base /contracts/).
import { mountApp } from "@/shared/mount";

import BillingView from "./billing/BillingView.vue";
import ContractsView from "./ContractsView.vue";
import ContractView from "./ContractView.vue";
import DashboardView from "./dashboard/DashboardView.vue";
import DecisionsView from "./decisions/DecisionsView.vue";
import ImportPage from "./import/ImportPage.vue";
import RenewalsView from "./renewals/RenewalsView.vue";
import SettingsPage from "./SettingsPage.vue";
import WaitingView from "./WaitingView.vue";

mountApp("contracts", {
  "contracts-home": DashboardView,
  "contracts-list": ContractsView,
  "contracts-billing": BillingView,
  "contracts-contract": ContractView,
  "contracts-renewals": RenewalsView,
  "contracts-decisions": DecisionsView,
  "contracts-import": ImportPage,
  "contracts-settings": SettingsPage,
  "contracts-waiting": WaitingView
});
