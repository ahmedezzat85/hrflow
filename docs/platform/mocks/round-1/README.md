# Round 1: Clients and Contracts

**The M5 screens (contracts and cover) are on [their own page](m5-screens.md)**, approved December 28, 2026 (D-087).

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- **Changed by D-083, and the plan wins:** clients are found with one search box, and the Clients page in Contracts lists only those with a contract or a deal. The tabs "No contract" and "Cover ended" and the Clients page in Support Desk's menu are not built. Cover and "bought through" are shown on each product, not on the client.
- Clients and distributors are the same records in both apps. In Support Desk their pages show no money and no contract actions, to keep them short. It is not a restriction: support staff see the amounts and work on contracts in Contracts (D-079).
- **New client is not a long form any more:** a client is added from the [search box](#client-search-box) or with the "New client" button, with only a name (CLI-3c, D-086). Similar names appear in both (CLI-3a).
- **M3 screens** are listed in [m3-story-plans.md](../../m3-story-plans.md), section 5, with the open points.
- **Instalments** (BIL-4) are not built (D-091). The other gaps of this round are drawn on the [M5 page](m5-screens.md).

## Client search box

Approved December 28, 2026 (D-085). One component, used in a new ticket, a new contract, "bought through" and the Clients page. It is drawn inside the New ticket window; the new contract step, "bought through" and the Clients page use the same field and list. Behaviour: [m3-story-plans.md](../../m3-story-plans.md) (CLI-1b, CLI-3a, CLI-3c).

- **"What is wrong?" under a chosen client** shows that the ticket carries on. The ticket's later fields belong to TKT-1 and are not redrawn here; do not ask the same thing twice.
- **Older screens** that show "site and client" in one field (the new contract step `New1`, `NewCovered`, `NewNot`, `NewFree`, `NewUnknown`) are replaced by this box for choosing the client.
- **A ticket with no client** can be opened by everyone (TKT-1): the button at the bottom left of the New ticket window, or the line in the list for a person who cannot add clients. It belongs to the window, not to the search box. A site that is not registered gets no separate path (owner, December 28, 2026).

| Screen | Id | Stories |
|---|---|---|
| [Before typing: recent clients](../round-4/screens/NewCall.webp) | `NewCall` | CLI-1b, TKT-1 |
| [By name](screens/SearchName.webp) | `SearchName` | CLI-1b |
| [By Arabic name](screens/SearchArabic.webp) | `SearchArabic` | CLI-1b |
| [By phone number](screens/SearchPhone.webp) | `SearchPhone` | CLI-1b |
| [No exact match: add as new](screens/SearchNoMatch.webp) | `SearchNoMatch` | CLI-3c |
| [Similar client](screens/SearchSimilar.webp) | `SearchSimilar` | CLI-3a |
| [Similar client chosen](screens/SearchSimilarOpened.webp) | `SearchSimilarOpened` | CLI-3a |
| [Client added](screens/SearchAdded.webp) | `SearchAdded` | CLI-3c |
| [Chosen: which site](screens/SearchSites.webp) | `SearchSites` | CLI-1b, TKT-1 |
| [Loading](screens/SearchLoading.webp) | `SearchLoading` | CLI-1b |
| [No permission to add](screens/SearchNoAccess.webp) | `SearchNoAccess` | CLI-3c, TKT-1 |
| [On a phone: recent clients](screens/PhoneSearch.webp) | `PhoneSearch` | CLI-1b |
| [On a phone: similar client](screens/PhoneSearchSimilar.webp) | `PhoneSearchSimilar` | CLI-3a |
| [On a phone: client added](screens/PhoneSearchAdded.webp) | `PhoneSearchAdded` | CLI-3c |

## Start: home, app switching and menus

| Screen | Id | Stories |
|---|---|---|
| [Contracts dashboard](screens/Dashboard.webp) (replaced by `DashMgr`, [M5](m5-screens.md)) | `Dashboard` | CON-8 |
| [Dashboard on a phone](screens/Phone.webp) | `Phone` | CON-8 |

## Client screens (D-086)

### Clients page

| Screen | Id | Stories |
|---|---|---|
| [Clients: search and added last](screens/Clients.webp) | `Clients` | CLI-1b |
| [Clients: two nearly equal names](screens/ClientsSearch.webp) | `ClientsSearch` | CLI-1b |
| [Clients, later: with a contract or a proposed deal](screens/ClientsDeals.webp) | `ClientsDeals` | CON-1c |
| [Clients: no clients yet](screens/ClientsEmpty.webp) | `ClientsEmpty` | CLI-1b |
| [New client: from the button](screens/ClientAdd.webp) | `ClientAdd` | CLI-3c |
| [New client: a similar name exists](screens/ClientAddTyped.webp) | `ClientAddTyped` | CLI-3c |

### Find a client from Support Desk

| Screen | Id | Stories |
|---|---|---|
| [Find a client from the top bar](screens/FindClient.webp) | `FindClient` | CLI-1b |
| [Find a client: add as new](screens/FindClientAdd.webp) | `FindClientAdd` | CLI-3c |

### Client page and products

| Screen | Id | Stories |
|---|---|---|
| [Client page: one site](screens/ClientOne.webp) | `ClientOne` | CLI-1b |
| [Client page: three sites, 12 product lines](screens/ClientSites.webp) | `ClientSites` | CLI-1b |
| [Edit details](screens/EditDetails.webp) | `EditDetails` | CLI-1b |
| [Add a product line](screens/ProductAdd.webp) | `ProductAdd` | CLI-6 |
| [Edit a product line](screens/ProductChange.webp) | `ProductChange` | CLI-6 |
| [Archive a product line](screens/ProductArchive.webp) | `ProductArchive` | CLI-6 |
| [Archive a client](screens/ClientArchive.webp) | `ClientArchive` | CLI-1b |
| [Client page: archived](screens/ClientArchived.webp) | `ClientArchived` | CLI-1b |
| [Client page: just added, nothing yet](screens/ClientNewEmpty.webp) | `ClientNewEmpty` | CLI-1b |
| [Client page from Support Desk: one site](screens/DClientOne.webp) | `DClientOne` | CLI-1b |
| [Just added from Support Desk](screens/ScNewClient.webp) | `ScNewClient` | CLI-3c |
| [Add its cloud product](screens/ScProduct.webp) | `ScProduct` | CLI-6 |
| [Cloud product through a distributor](screens/ScProductFilled.webp) | `ScProductFilled` | CLI-6 |
| [Client with its cloud product](screens/ScSaved.webp) | `ScSaved` | CLI-6 |
| [Phone: client page](screens/PhoneClient.webp) | `PhoneClient` | CLI-1b |

### Client page with cover

| Screen | Id | Stories |
|---|---|---|
| [Client page, later: cover on each product](screens/Client.webp) (replaced by `CovSite`, [M5](m5-screens.md)) | `Client` | CON-3b |
| [Client page, later: to confirm](screens/ClientToConfirm.webp) (replaced by `CovCloud`, [M5](m5-screens.md)) | `ClientToConfirm` | CON-3b |
| [Client page, later, in Support Desk](screens/DClient.webp) (replaced by `CovDesk`, [M5](m5-screens.md)) | `DClient` | CON-3b |

### Sites

| Screen | Id | Stories |
|---|---|---|
| [Add a site](screens/SiteNew.webp) | `SiteNew` | CLI-2 |
| [After the second site: names appear](screens/SiteSecond.webp) | `SiteSecond` | CLI-2 |
| [Edit a site](screens/SiteChange.webp) | `SiteChange` | CLI-2 |
| [Archive a site](screens/SiteArchive.webp) | `SiteArchive` | CLI-2 |

### Contacts

| Screen | Id | Stories |
|---|---|---|
| [Add a contact](screens/ContactNew.webp) | `ContactNew` | CLI-2 |
| [Edit a contact](screens/ContactChange.webp) | `ContactChange` | CLI-2 |
| [Archive a contact](screens/ContactArchive.webp) | `ContactArchive` | CLI-2 |
| [Main contact changed](screens/ContactMain.webp) | `ContactMain` | CLI-2 |

### Someone else changed this

| Screen | Id | Stories |
|---|---|---|
| [Someone else changed this: site](screens/SiteConflict.webp) | `SiteConflict` | CLI-1b |
| [Saved after checking](screens/SiteSaved.webp) | `SiteSaved` | CLI-1b |
| [Someone else changed this: details](screens/DetailsConflict.webp) | `DetailsConflict` | CLI-1b |
| [Someone else changed this: product line](screens/ProductConflict.webp) | `ProductConflict` | CLI-6 |
| [Someone else changed this: contact](screens/ContactConflict.webp) | `ContactConflict` | CLI-1b |

### Supported products

| Screen | Id | Stories |
|---|---|---|
| [Supported products](screens/Products.webp) | `Products` | CLI-4 |
| [Change product settings](screens/ProductSettings.webp) | `ProductSettings` | CLI-4 |

### Distributors

| Screen | Id | Stories |
|---|---|---|
| [Distributor list](screens/Distributors.webp) | `Distributors` | CLI-5 |
| [Distributor page](screens/Distributor.webp) | `Distributor` | CLI-5 |
| [New distributor: search first](screens/DistNew.webp) | `DistNew` | CLI-5 |
| [New distributor: an existing client](screens/DistNewChosen.webp) | `DistNewChosen` | CLI-5 |
| [New distributor: added by name](screens/DistNewAdded.webp) | `DistNewAdded` | CLI-5 |
| [Phone: distributor list](screens/PhoneDistributors.webp) | `PhoneDistributors` | CLI-5 |

### The search box in other forms

| Screen | Id | Stories |
|---|---|---|
| [Found by phone: a hospital](screens/SearchPhoneHospital.webp) | `SearchPhoneHospital` | CLI-1b |
| ["Bought through": choose a distributor](screens/ProductAddPick.webp) | `ProductAddPick` | CLI-6 |
| [New contract: choose the client](screens/New1.webp) (replaced by `N1`, [M5](m5-screens.md)) | `New1` | CON-1d |

## Contracts

| Screen | Id | Stories |
|---|---|---|
| [Contract list](screens/Contracts.webp) (replaced by `CList`, [M5](m5-screens.md)) | `Contracts` | CON-1, CON-3, BIL-3 |
| [Quick view panel](screens/Panel.webp) (replaced by `PAgreed`, [M5](m5-screens.md)) | `Panel` | CON-1, BIL-3 |
| [not covered yet](screens/Contract.webp) (replaced by `CAgreed`, [M5](m5-screens.md)) | `Contract` | CON-1, CON-3, CON-10, BIL-3 |
| [Release cover early](screens/Release.webp) (replaced by `RelNow`, [M5](m5-screens.md)) | `Release` | CON-5 |
| [covered](screens/Contract298.webp) (replaced by `CActive`, [M5](m5-screens.md)) | `Contract298` | CON-3, CON-4, CON-10 |
| [Add a site or product](screens/AddSite.webp) (replaced by `AddLines`, [M5](m5-screens.md)) | `AddSite` | CON-4 |

## New contract, step by step

| Screen | Id | Stories |
|---|---|---|
| [Client](screens/New1.webp) (replaced by `N1`, [M5](m5-screens.md)) | `New1` | CON-1, CON-4 |
| [Sites and products](screens/New2.webp) (replaced by `N2`, [M5](m5-screens.md)) | `New2` | CON-1, CON-4 |
| [Prices](screens/New3.webp) (replaced by `N3`, [M5](m5-screens.md)) | `New3` | CON-1, CON-2 |
| [Dates and file](screens/New4.webp) (replaced by `N4`, [M5](m5-screens.md)) | `New4` | CON-1, CON-10 |
| [Check and save](screens/New5.webp) (replaced by `N5`, [M5](m5-screens.md)) | `New5` | CON-1, CON-4 |

## Renewals and billing

| Screen | Id | Stories |
|---|---|---|
| [Renewals](screens/Renewals.webp) (replaced by `RenYear`, [M5](m5-screens.md)) | `Renewals` | CON-6 |
| [Renew a contract](screens/Renew.webp) (replaced by `RenS2`, [M5](m5-screens.md)) | `Renew` | CON-6 |
| [Billing requests](screens/Billing.webp) | `Billing` | BIL-1, BIL-3 |

## Setup

| Screen | Id | Stories |
|---|---|---|
| [SLA policies](screens/SLA.webp) (replaced by `SlaList`, [M5](m5-screens.md)) | `SLA` | CON-7 |
| [Supported products](screens/Products.webp) | `Products` | CLI-4, SYS-1 |
| [Import](screens/Import.webp) (replaced by `ImpStart`, [M5](m5-screens.md)) | `Import` | CON-9 |
| [Import preview](screens/ImportPreview.webp) (replaced by `ImpPreview`, [M5](m5-screens.md)) | `ImportPreview` | CON-9 |

## Contracts: grace, Finance answers, free year, distributors

| Screen | Id | Stories |
|---|---|---|
| [Renewals: free first year](screens/RenewalsFree.webp) (replaced by `RenFree`, [M5](m5-screens.md)) | `RenewalsFree` | CON-6, CON-11 |
| [Give grace](screens/GraceGive.webp) (replaced by `Grace`, [M5](m5-screens.md)) | `GraceGive` | CON-5 |
| [Renewals: grace given](screens/RenewalsGrace.webp) | `RenewalsGrace` | CON-5 |
| [Billing: waiting for Finance](screens/BillAsked.webp) | `BillAsked` | BIL-1, BIL-3 |
| [Refused by Finance](screens/BillRefused.webp) | `BillRefused` | BIL-2 |
| [Billing: sent again](screens/BillSent.webp) | `BillSent` | BIL-1, BIL-2 |

## Finance: the draft from Contracts (accountant, HRFlow’s Sales invoices page)

| Screen | Id | Stories |
|---|---|---|
| [Billing: Finance sent it](screens/BillSentSS.webp) | `BillSentSS` | BIL-3 |
| [Billing: paid](screens/BillPaid.webp) | `BillPaid` | BIL-3 |
| [Billing: Finance refused it](screens/BillRefusedSS.webp) | `BillRefusedSS` | BIL-2 |

## Results after adding a site and after importing

| Screen | Id | Stories |
|---|---|---|
| [Contract: a site added](screens/Contract298Added.webp) (replaced by `AddedOk`, [M5](m5-screens.md)) | `Contract298Added` | CON-4 |
| [Import: done](screens/ImportDone.webp) (replaced by `ImpDone`, [M5](m5-screens.md)) | `ImportDone` | CON-9 |
