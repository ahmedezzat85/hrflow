# Round 1: Clients and Contracts

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- **Changed by D-083, and the plan wins:** clients are found with one search box, and the Clients page in Contracts lists only those with a contract or a deal. The tabs "No contract" and "Cover ended" and the Clients page in Support Desk's menu are not built. Cover and "bought through" are shown on each product, not on the client.
- Clients and distributors are the same records in both apps. In Support Desk their pages show no money and no contract actions, to keep them short. It is not a restriction: support staff see the amounts and work on contracts in Contracts (D-079).
- **Differs from the plan, and the plan wins:** the Supported products screen lets you add a product. Products are added in HRFlow; the built screen has "we support this" and "invoice its support as" and "support is included in the subscription" instead (CLI-4).
- **New client is not a separate form any more:** a client is added from the [search box](#client-search-box) with only a name (CLI-3c, D-084). Similar names appear there (CLI-3a). The `NewClient` screen is not built.
- **All screens still to draw for M3** are listed in [m3-story-plans.md](../../m3-story-plans.md), section 5.
- **Missing from the SLA screen:** the "not confirmed" mark on targets (CON-7).
- **Not drawn:** a proposed deal with owner, follow-up date and "lost" with a reason (CON-1); adding or editing a site or contact outside a new contract (CLI-2); a special SLA policy on one contract (CON-7); replacing a signed file (CON-10); instalments (BIL-4); moving a duplicate client (CON-12); the products a client uses (CLI-6); cloud and free cover (CON-13).

## Client search box

Approved December 28, 2026 (D-084). One component, used in a new ticket, a new contract, "bought through" and the Clients page. It is drawn inside the New ticket window; the other three places use the same field and list and are not drawn yet. Behaviour: [m3-story-plans.md](../../m3-story-plans.md) (CLI-1, CLI-3a, CLI-3c).

- **"What is wrong?" under a chosen client** shows that the ticket carries on. The ticket's later fields belong to TKT-1 and are not redrawn here; do not ask the same thing twice.
- **Older screens** that show "site and client" in one field (the new contract step `New1`, `NewCovered`, `NewNot`, `NewFree`, `NewUnknown`) are replaced by this box for choosing the client.
- **A ticket with no client** can be opened by everyone (TKT-1): the button at the bottom left of the New ticket window, or the line in the list for a person who cannot add clients. It belongs to the window, not to the search box. A site that is not registered gets no separate path (owner, December 28, 2026).

| Screen | Id | Stories |
|---|---|---|
| [Before typing: recent clients](../round-4/screens/NewCall.webp) | `NewCall` | CLI-1, TKT-1 |
| [By name](screens/SearchName.webp) | `SearchName` | CLI-1 |
| [By Arabic name](screens/SearchArabic.webp) | `SearchArabic` | CLI-1 |
| [By phone number](screens/SearchPhone.webp) | `SearchPhone` | CLI-1 |
| [No exact match: add as new](screens/SearchNoMatch.webp) | `SearchNoMatch` | CLI-3c |
| [Similar client](screens/SearchSimilar.webp) | `SearchSimilar` | CLI-3a |
| [Similar client chosen](screens/SearchSimilarOpened.webp) | `SearchSimilarOpened` | CLI-3a |
| [Client added](screens/SearchAdded.webp) | `SearchAdded` | CLI-3c |
| [Chosen: which site](screens/SearchSites.webp) | `SearchSites` | CLI-1, TKT-1 |
| [Loading](screens/SearchLoading.webp) | `SearchLoading` | CLI-1 |
| [No permission to add](screens/SearchNoAccess.webp) | `SearchNoAccess` | CLI-3c, TKT-1 |
| [On a phone: recent clients](screens/PhoneSearch.webp) | `PhoneSearch` | CLI-1 |
| [On a phone: similar client](screens/PhoneSearchSimilar.webp) | `PhoneSearchSimilar` | CLI-3a |
| [On a phone: client added](screens/PhoneSearchAdded.webp) | `PhoneSearchAdded` | CLI-3c |

## Start: home, app switching and menus

| Screen | Id | Stories |
|---|---|---|
| [Contracts dashboard](screens/Dashboard.webp) | `Dashboard` | CON-8 |
| [Dashboard on a phone](screens/Phone.webp) | `Phone` | CON-8 |

## Clients and sites

| Screen | Id | Stories |
|---|---|---|
| [Client list](screens/Clients.webp) | `Clients` | CLI-1 |
| [New client](screens/NewClient.webp) | `NewClient` | CLI-3 |
| [Client page](screens/Client.webp) | `Client` | CLI-1, TKT-8 |

## Contracts

| Screen | Id | Stories |
|---|---|---|
| [Contract list](screens/Contracts.webp) | `Contracts` | CON-1, CON-3, BIL-3 |
| [Quick view panel](screens/Panel.webp) | `Panel` | CON-1, BIL-3 |
| [not covered yet](screens/Contract.webp) | `Contract` | CON-1, CON-3, CON-10, BIL-3 |
| [Release cover early](screens/Release.webp) | `Release` | CON-5 |
| [covered](screens/Contract298.webp) | `Contract298` | CON-3, CON-4, CON-10 |
| [Add a site or product](screens/AddSite.webp) | `AddSite` | CON-4 |

## New contract, step by step

| Screen | Id | Stories |
|---|---|---|
| [Client](screens/New1.webp) | `New1` | CON-1, CON-4 |
| [Sites and products](screens/New2.webp) | `New2` | CON-1, CON-4 |
| [Prices](screens/New3.webp) | `New3` | CON-1, CON-2 |
| [Dates and file](screens/New4.webp) | `New4` | CON-1, CON-10 |
| [Check and save](screens/New5.webp) | `New5` | CON-1, CON-4 |

## Renewals and billing

| Screen | Id | Stories |
|---|---|---|
| [Renewals](screens/Renewals.webp) | `Renewals` | CON-6 |
| [Renew a contract](screens/Renew.webp) | `Renew` | CON-6 |
| [Billing requests](screens/Billing.webp) | `Billing` | BIL-1, BIL-3 |

## Setup

| Screen | Id | Stories |
|---|---|---|
| [SLA policies](screens/SLA.webp) | `SLA` | CON-7 |
| [Supported products](screens/Products.webp) | `Products` | CLI-4, SYS-1 |
| [Import](screens/Import.webp) | `Import` | CON-9 |
| [Import preview](screens/ImportPreview.webp) | `ImportPreview` | CON-9 |

## Clients: one directory

| Screen | Id | Stories |
|---|---|---|
| [Under contract](screens/ClientsContract.webp) | `ClientsContract` | CLI-1 |
| [Free first year](screens/ClientsFree.webp) | `ClientsFree` | CLI-1, CON-11 |
| [Cover ended](screens/ClientsEnded.webp) | `ClientsEnded` | CLI-1 |
| [No contract](screens/ClientsNone.webp) | `ClientsNone` | CLI-1 |
| [A client in the free year](screens/ClientNew.webp) | `ClientNew` | CLI-1, CON-11 |
| [Distributors](screens/Distributors.webp) | `Distributors` | CLI-5 |
| [One distributor’s clients](screens/DistClients.webp) | `DistClients` | CLI-5 |

## The same Clients pages, opened from Support Desk (support engineer: no money, no contract actions)

| Screen | Id | Stories |
|---|---|---|
| [Client list](screens/DClients.webp) | `DClients` | CLI-1 |
| [Under contract](screens/DClientsContract.webp) | `DClientsContract` | CLI-1 |
| [Free first year](screens/DClientsFree.webp) | `DClientsFree` | CLI-1, CON-11 |
| [Cover ended](screens/DClientsEnded.webp) | `DClientsEnded` | CLI-1 |
| [No contract](screens/DClientsNone.webp) | `DClientsNone` | CLI-1 |
| [A client in the free year](screens/DClientNew.webp) | `DClientNew` | CLI-1, CON-11 |
| [Client page](screens/DClient.webp) | `DClient` | CLI-1, TKT-8 |
| [Distributors](screens/DDistributors.webp) | `DDistributors` | CLI-5 |
| [One distributor’s clients](screens/DDistClients.webp) | `DDistClients` | CLI-5 |
| [A distributor](screens/DDistributor.webp) | `DDistributor` | CLI-5 |

## Contracts: grace, Finance answers, free year, distributors

| Screen | Id | Stories |
|---|---|---|
| [Renewals: free first year](screens/RenewalsFree.webp) | `RenewalsFree` | CON-6, CON-11 |
| [Give grace](screens/GraceGive.webp) | `GraceGive` | CON-5 |
| [Renewals: grace given](screens/RenewalsGrace.webp) | `RenewalsGrace` | CON-5 |
| [Billing: waiting for Finance](screens/BillAsked.webp) | `BillAsked` | BIL-1, BIL-3 |
| [Refused by Finance](screens/BillRefused.webp) | `BillRefused` | BIL-2 |
| [Billing: sent again](screens/BillSent.webp) | `BillSent` | BIL-1, BIL-2 |
| [A distributor](screens/Distributor.webp) | `Distributor` | CLI-5 |
| [New distributor](screens/DistNew.webp) | `DistNew` | CLI-5 |

## Finance: the draft from Contracts (accountant, HRFlow’s Sales invoices page)

| Screen | Id | Stories |
|---|---|---|
| [Billing: Finance sent it](screens/BillSentSS.webp) | `BillSentSS` | BIL-3 |
| [Billing: paid](screens/BillPaid.webp) | `BillPaid` | BIL-3 |
| [Billing: Finance refused it](screens/BillRefusedSS.webp) | `BillRefusedSS` | BIL-2 |

## Results after adding a site and after importing

| Screen | Id | Stories |
|---|---|---|
| [Contract: a site added](screens/Contract298Added.webp) | `Contract298Added` | CON-4 |
| [Import: done](screens/ImportDone.webp) | `ImportDone` | CON-9 |
