# Round 3: Installed systems

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- One details pane per site: systems, support records and follow-ups. No separate installed-versions tab.
- Product releases are kept inside Supported products. "Sites, Behind" is the version report.
- **Not drawn:** recording "version found on inspection" (SYS-3), and the spreadsheet import of current systems (SYS-5).

## Mock-ups for M8, approved December 29, 2026

Drawn December 29, 2026 for the owner: [source](m8-new-screens.html), pictures in `screens-m8/`. The list, and what each is needed for, is in [m8-story-plans.md](../../m8-story-plans.md), section 5.

## Sites · Site details pane

| Screen | Id | Stories |
|---|---|---|
| [Site pane: systems](screens/Site.webp) | `Site` | SYS-2 |
| [Site pane: support](screens/SiteSupport.webp) | `SiteSupport` | SYS-2, TKT-8 |
| [No follow-ups yet](screens/SiteFollow.webp) | `SiteFollow` | SYS-6 |
| [opened](screens/Connection.webp) | `Connection` | SYS-4 |
| [Add a system](screens/AddSystem.webp) | `AddSystem` | SYS-2 |

## Sites · A site that needs attention

| Screen | Id | Stories |
|---|---|---|
| [Old version with a known fault](screens/SiteOut.webp) | `SiteOut` | SYS-2 |
| [Its tickets](screens/OutSupport.webp) | `OutSupport` | SYS-2, TKT-8 |
| [one overdue](screens/OutFollow.webp) | `OutFollow` | SYS-6 |
| [Add a follow-up](screens/AddFollow.webp) | `AddFollow` | SYS-6 |
| [Mark it done](screens/FollowDone.webp) | `FollowDone` | SYS-6 |
| [After marking done](screens/FollowSaved.webp) | `FollowSaved` | SYS-6 |

## Sites · Version history inside the pane

| Screen | Id | Stories |
|---|---|---|
| [Version history](screens/History.webp) | `History` | SYS-3 |
| [Record a change](screens/RecordChange.webp) | `RecordChange` | SYS-3 |
| [After saving](screens/HistoryAfter.webp) | `HistoryAfter` | SYS-3 |

## Sites · Emergency unit

| Screen | Id | Stories |
|---|---|---|
| [Systems](screens/SiteEr.webp) | `SiteEr` | SYS-2 |
| [No tickets yet](screens/ErSupport.webp) | `ErSupport` | SYS-2, TKT-8 |
| [Follow-ups](screens/ErFollow.webp) | `ErFollow` | SYS-6 |

## Sites · Finding sites

| Screen | Id | Stories |
|---|---|---|
| [Clients page: Sites view](screens/Sites.webp) | `Sites` | SYS-2 |
| [Sites that are behind](screens/SitesBehind.webp) | `SitesBehind` | SYS-5 |
| [Who runs Worklist 8.0](screens/SitesWl.webp) | `SitesWl` | SYS-5 |
| [Overdue follow-ups](screens/SitesDue.webp) | `SitesDue` | SYS-6 |

## Sites · Product versions, inside Supported products

| Screen | Id | Stories |
|---|---|---|
| [Worklist versions](screens/ProductWl.webp) | `ProductWl` | SYS-1 |
| [Add a version](screens/AddVersion.webp) | `AddVersion` | SYS-1 |
| [PACS versions](screens/ProductPacs.webp) | `ProductPacs` | SYS-1 |
| [Dictation versions](screens/ProductDict.webp) | `ProductDict` | SYS-1 |

## Sites · On a phone

| Screen | Id | Stories |
|---|---|---|
| [Systems](screens/PhoneSite.webp) | `PhoneSite` | SYS-2 |
| [Support](screens/PhoneSupport.webp) | `PhoneSupport` | SYS-2 |
| [Follow-ups](screens/PhoneFollow.webp) | `PhoneFollow` | SYS-6 |

## The same Clients pages, opened from Support Desk (support engineer: no money, no contract actions)

| Screen | Id | Stories |
|---|---|---|
| [Clients page: Sites view](screens/DSites.webp) | `DSites` | SYS-2 |
| [Sites that are behind](screens/DSitesBehind.webp) | `DSitesBehind` | SYS-5 |
| [Who runs Worklist 8.0](screens/DSitesWl.webp) | `DSitesWl` | SYS-5 |
| [Overdue follow-ups](screens/DSitesDue.webp) | `DSitesDue` | SYS-6 |
| [Site pane: systems](screens/DSite.webp) | `DSite` | SYS-2 |
| [Site pane: support](screens/DSiteSupport.webp) | `DSiteSupport` | SYS-2, TKT-8 |
| [No follow-ups yet](screens/DSiteFollow.webp) | `DSiteFollow` | SYS-6 |
| [opened](screens/DConnection.webp) | `DConnection` | SYS-4 |
| [Add a system](screens/DAddSystem.webp) | `DAddSystem` | SYS-2 |
| [Old version with a known fault](screens/DSiteOut.webp) | `DSiteOut` | SYS-2 |
| [Its tickets](screens/DOutSupport.webp) | `DOutSupport` | SYS-2, TKT-8 |
| [one overdue](screens/DOutFollow.webp) | `DOutFollow` | SYS-6 |
| [Add a follow-up](screens/DAddFollow.webp) | `DAddFollow` | SYS-6 |
| [Mark it done](screens/DFollowDone.webp) | `DFollowDone` | SYS-6 |
| [After marking done](screens/DFollowSaved.webp) | `DFollowSaved` | SYS-6 |
| [Version history](screens/DHistory.webp) | `DHistory` | SYS-3 |
| [Record a change](screens/DRecordChange.webp) | `DRecordChange` | SYS-3 |
| [After saving](screens/DHistoryAfter.webp) | `DHistoryAfter` | SYS-3 |
| [Systems](screens/DSiteEr.webp) | `DSiteEr` | SYS-2 |
| [No tickets yet](screens/DErSupport.webp) | `DErSupport` | SYS-2, TKT-8 |
| [Follow-ups](screens/DErFollow.webp) | `DErFollow` | SYS-6 |
