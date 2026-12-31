// The Support Desk app (base /desk/).
import { mountApp } from "@/shared/mount";
import SitesList from "@/systems/SitesList.vue";

import DecisionsPage from "./decisions/DecisionsPage.vue";
import FaultsView from "./faults/FaultsView.vue";
import FaultView from "./faults/FaultView.vue";
import NoticesView from "./notices/NoticesView.vue";
import QueueView from "./queue/QueueView.vue";
import SettingsPage from "./SettingsPage.vue";
import NewTicket from "./ticket/NewTicket.vue";
import TicketView from "./ticket/TicketView.vue";

mountApp("desk", {
  "desk-home": QueueView, "desk-new": NewTicket, "desk-ticket": TicketView, "desk-settings": SettingsPage, "desk-sites": SitesList,
  "desk-notices": NoticesView, "desk-faults": FaultsView, "desk-fault": FaultView, "desk-decisions": DecisionsPage });
