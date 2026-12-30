// The Support Desk app (base /desk/).
import { mountApp } from "@/shared/mount";
import SitesList from "@/systems/SitesList.vue";

import SettingsPage from "./SettingsPage.vue";
import NewTicket from "./ticket/NewTicket.vue";
import TicketView from "./ticket/TicketView.vue";

mountApp("desk", { "desk-new": NewTicket, "desk-ticket": TicketView, "desk-settings": SettingsPage, "desk-sites": SitesList });
