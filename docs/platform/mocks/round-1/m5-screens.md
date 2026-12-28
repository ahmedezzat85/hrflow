# M5 screens: contracts and cover

**Approved by the owner, December 28, 2026 (D-087).** Design only: no M5 code is written. These are part of [round 1](README.md) and replace the older screens named in the last column. All names, numbers and clients are invented.

Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets). Rules: [m5-story-plans.md](../../m5-story-plans.md). Where they disagree, the plan wins.

- Where two layouts were drawn, the chosen one is used: cover shown by site (`CovSite`, not `CovAnswer`), and moving a duplicate client in a step window (`DupA`, not the side-by-side page `DupB`).
- **Not drawn:** phone versions beyond the contract list, contract page, client cover lines, answering an early release, "Waiting for confirmation" and the dashboard; the import template file; invoices and payments (M6).
- Screenshots are of the light theme. The prototype also shows dark.

## 1. Contract list

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Contracts: list](screens/CList.webp) | `CList` | CON-1c | Replaces Contracts |
| [Contracts: proposed tab](screens/CTabProposed.webp) | `CTabProposed` | CON-1c | New |
| [Contracts: agreed tab](screens/CTabAgreed.webp) | `CTabAgreed` | CON-1c | New |
| [Contracts: active tab](screens/CTabActive.webp) | `CTabActive` | CON-1c | New |
| [Contracts: ended tab](screens/CTabEnded.webp) | `CTabEnded` | CON-1c | New |
| [Contracts: lost tab](screens/CTabLost.webp) | `CTabLost` | CON-1c | New |
| [Contracts: cancelled tab](screens/CTabCancelled.webp) | `CTabCancelled` | CON-1c | New |
| [Contracts: search by client](screens/CSearch.webp) | `CSearch` | CON-1c | New |
| [Contracts: nothing found](screens/CNone.webp) | `CNone` | CON-1c | New |
| [Contracts: no contracts yet](screens/CEmpty.webp) | `CEmpty` | CON-1c | Replaces Empty |
| [Phone: contract list](screens/PhoneCList.webp) | `PhoneCList` | CON-1c | New |

## 2. Contract page and quick view

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Contract page: proposed](screens/CProposed.webp) | `CProposed` | CON-1c | New |
| [Contract page: proposed, Olive Court Clinic](screens/CBare.webp) | `CBare` | CON-1c | New |
| [Contract page: proposed, Cedar Gate Hospital](screens/CClash.webp) | `CClash` | CON-1c | New |
| [Contract page: agreed, not covered yet](screens/CAgreed.webp) | `CAgreed` | CON-1c | Replaces Contract |
| [Contract page: agreed, Nile Reed Clinic](screens/CNileAgreed.webp) | `CNileAgreed` | CON-1c | New |
| [Contract page: active](screens/CActive.webp) | `CActive` | CON-1c | Replaces Contract298 |
| [Contract page: active, Delta Gate Radiology](screens/CDelta.webp) | `CDelta` | CON-1c | New |
| [Contract page: active, مستشفى الكوكب الأزرق التخصصي](screens/CPlanet.webp) | `CPlanet` | CON-1c | New |
| [Contract page: 30 lines](screens/CLong.webp) | `CLong` | CON-1c | New |
| [Contract page: ended](screens/CEnded.webp) | `CEnded` | CON-1c | New |
| [Contract page: lost](screens/CLost.webp) | `CLost` | CON-1c | New |
| [Contract page: cancelled, Al Noor Dental Center](screens/CCancelled.webp) | `CCancelled` | CON-1c | New |
| [Contract page: the split of the total](screens/CSplit.webp) | `CSplit` | CON-1c, CON-2 | New |
| [Quick view: proposed](screens/PProposed.webp) | `PProposed` | CON-1c | New |
| [Quick view: proposed, Olive Court Clinic](screens/PBare.webp) | `PBare` | CON-1c | New |
| [Quick view: proposed, Cedar Gate Hospital](screens/PClash.webp) | `PClash` | CON-1c | New |
| [Quick view: agreed, not covered yet](screens/PAgreed.webp) | `PAgreed` | CON-1c | Replaces Panel |
| [Quick view: agreed, Nile Reed Clinic](screens/PNileAgreed.webp) | `PNileAgreed` | CON-1c | New |
| [Quick view: active](screens/PActive.webp) | `PActive` | CON-1c | New |
| [Quick view: active, Delta Gate Radiology](screens/PDelta.webp) | `PDelta` | CON-1c | New |
| [Quick view: active, مستشفى الكوكب الأزرق التخصصي](screens/PPlanet.webp) | `PPlanet` | CON-1c | New |
| [Quick view: 30 lines](screens/PLong.webp) | `PLong` | CON-1c | New |
| [Quick view: ended](screens/PEnded.webp) | `PEnded` | CON-1c | New |
| [Quick view: lost](screens/PLost.webp) | `PLost` | CON-1c | New |
| [Quick view: cancelled, Al Noor Dental Center](screens/PCancelled.webp) | `PCancelled` | CON-1c | New |
| [Contract page: agreed, seen by an officer](screens/CAgreedOfficer.webp) | `CAgreedOfficer` | CON-1c, CON-5a | New |
| [Phone: contract page](screens/PhoneContract.webp) | `PhoneContract` | CON-1c | New |

## 3. Moving a deal along

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Mark as agreed](screens/MarkAgreed.webp) | `MarkAgreed` | CON-1b, CON-1c | New |
| [Just marked as agreed](screens/CJustAgreed.webp) | `CJustAgreed` | CON-1c | New |
| [Mark as agreed: what is missing](screens/AgreeMissing.webp) | `AgreeMissing` | CON-1b, CON-1c | New |
| [Lost, with a reason](screens/LostAsk.webp) | `LostAsk` | CON-1b, CON-1c | New |
| [Just marked as lost](screens/CJustLost.webp) | `CJustLost` | CON-1c | New |
| [Back to proposed](screens/BackAsk.webp) | `BackAsk` | CON-1b, CON-1c | New |
| [Back to proposed: done](screens/CBack.webp) | `CBack` | CON-1c | New |
| [Edit deal: owner and follow-up](screens/DealEdit.webp) | `DealEdit` | CON-1c | New |
| [Edit deal: someone else changed it](screens/DealConflict.webp) | `DealConflict` | CON-1c | New |

## 4. New contract

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [New contract 1: client](screens/N1.webp) | `N1` | CON-1d | Replaces New1 |
| [New contract 1: add a new client](screens/N1typed.webp) | `N1typed` | CON-1d | New |
| [New contract 2: sites and products](screens/N2.webp) | `N2` | CON-1d | Replaces New2 |
| [New contract 2: one distributor](screens/N2one.webp) | `N2one` | CON-1d | New |
| [New contract 2: a new client with no products](screens/N2new.webp) | `N2new` | CON-1d | New |
| [New contract 3: prices, two distributors](screens/N3.webp) | `N3` | CON-1d | Replaces New3 |
| [New contract 3: one distributor, filled in](screens/N3one.webp) | `N3one` | CON-1d | New |
| [New contract 3: the split](screens/N3split.webp) | `N3split` | CON-1d, CON-2 | New |
| [New contract 3: a price for each line](screens/N3lines.webp) | `N3lines` | CON-1d, CON-2 | New |
| [New contract 4: dates and signed file](screens/N4.webp) | `N4` | CON-1d, CON-10 | Replaces New4 |
| [New contract 4: new dates hit existing cover](screens/N4clash.webp) | `N4clash` | CON-1d | New |
| [New contract 5: check](screens/N5.webp) | `N5` | CON-1d | Replaces New5 |
| [New contract 5: owner and follow-up for a deal](screens/N5deal.webp) | `N5deal` | CON-1d | New |
| [Saved as a deal](screens/CSavedDeal.webp) | `CSavedDeal` | CON-1d | New |
| [Saved as agreed](screens/CSavedAgreed.webp) | `CSavedAgreed` | CON-1d | New |

## 5. Refused: already covered

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Refused: already covered](screens/AgreeRefused.webp) | `AgreeRefused` | CON-1b, CON-3a | New |

## 6. Signed file

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Signed file: none yet](screens/CNoFile.webp) | `CNoFile` | CON-10 | New |
| [Signed file: add](screens/FileAdd.webp) | `FileAdd` | CON-10 | New |
| [Signed file: being scanned](screens/CFileScan.webp) | `CFileScan` | CON-10 | New |
| [Signed file: ready](screens/CFileDone.webp) | `CFileDone` | CON-10 | New |
| [Signed file: refused](screens/CFileRefused.webp) | `CFileRefused` | CON-10 | New |
| [Signed file: replace](screens/FileReplace.webp) | `FileReplace` | CON-10 | New |
| [Signed file: replaced](screens/CFileTwo.webp) | `CFileTwo` | CON-10 | New |
| [Signed file: earlier versions](screens/FileVersions.webp) | `FileVersions` | CON-10 | New |

## 7. Cover on each product

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Client page: by site (chosen)](screens/CovSite.webp) | `CovSite` | CON-3b | Replaces Client |
| [Client page A: only not covered](screens/CovNot.webp) | `CovNot` | CON-3b | New |
| [Client page A: only to confirm](screens/CovConfirmOnly.webp) | `CovConfirmOnly` | CON-3b | New |
| [Client page A: only covered](screens/CovCovered.webp) | `CovCovered` | CON-3b | New |
| [Client page B (not chosen): grouped by answer](screens/CovAnswer.webp) | `CovAnswer` | CON-3b | New |
| [Client page A: seen by an officer](screens/CovOfficer.webp) | `CovOfficer` | CON-3b | New |
| [Client page in Support Desk](screens/CovDesk.webp) | `CovDesk` | CON-3b | Replaces DClient |
| [Phone: client cover lines](screens/PhoneCover.webp) | `PhoneCover` | CON-3b | New |

## 8. Cloud cover

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [New cloud client: to confirm](screens/CovCloud.webp) | `CovCloud` | CON-13 | Replaces ClientToConfirm |
| [New cloud client: seen by an officer](screens/CovCloudOfficer.webp) | `CovCloudOfficer` | CON-13 | New |
| [Confirm a cloud subscription](screens/CloudConfirm2.webp) | `CloudConfirm2` | CON-13 | New |
| [Confirmed](screens/CloudOk.webp) | `CloudOk` | CON-13 | New |
| [Refuse a cloud subscription](screens/CloudRefuse.webp) | `CloudRefuse` | CON-13 | New |
| [Refused](screens/CloudRefused.webp) | `CloudRefused` | CON-13 | New |
| [Set cloud cover](screens/CloudSet.webp) | `CloudSet` | CON-13 | New |
| [Change cloud cover](screens/CloudChange2.webp) | `CloudChange2` | CON-13 | New |
| [Changed: has an end date](screens/CloudUntil.webp) | `CloudUntil` | CON-13 | New |
| [End cloud cover](screens/CloudEnd.webp) | `CloudEnd` | CON-13 | New |
| [Cloud cover ended](screens/CloudEnded.webp) | `CloudEnded` | CON-13 | New |
| [Confirm or refuse, from the client page](screens/CloudConfirm.webp) | `CloudConfirm` | CON-13 | New |
| [Client page: confirmed](screens/CovConfirmed.webp) | `CovConfirmed` | CON-13 | New |
| [Client page: refused, with reason](screens/CovRefused.webp) | `CovRefused` | CON-13 | New |
| [Change cloud cover, from the client page](screens/CloudChange.webp) | `CloudChange` | CON-13 | New |
| [End cloud cover, from the client page](screens/CloudEndCG.webp) | `CloudEndCG` | CON-13 | New |

## 9. Waiting for confirmation

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Waiting for confirmation](screens/WaitList.webp) | `WaitList` | CON-13 | New |
| [Waiting for confirmation: empty](screens/WaitEmpty.webp) | `WaitEmpty` | CON-13 | New |
| [Phone: waiting for confirmation](screens/PhoneWait.webp) | `PhoneWait` | CON-13 | New |

## 10. Free, by our decision

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Give free cover](screens/FreeSet.webp) | `FreeSet` | CON-13 | New |
| [Free cover given](screens/FreeDone.webp) | `FreeDone` | CON-13 | New |
| [Change free cover](screens/FreeChange.webp) | `FreeChange` | CON-13 | New |
| [End free cover](screens/FreeEnd.webp) | `FreeEnd` | CON-13 | New |
| [Free cover ended](screens/FreeEnded.webp) | `FreeEnded` | CON-13 | New |

## 11. Start the free year

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Start the free year](screens/FreeYear.webp) | `FreeYear` | CON-11 | New |
| [Start the free year: date missing](screens/FreeYearDate.webp) | `FreeYearDate` | CON-11 | New |
| [Start the free year: already over](screens/FreeYearOver.webp) | `FreeYearOver` | CON-11 | New |
| [Free year started](screens/FreeYearDone.webp) | `FreeYearDone` | CON-11 | New |
| [Officer: start the free year](screens/FreeYearOfficer.webp) | `FreeYearOfficer` | CON-11 | New |
| [Officer: free year started](screens/FreeYearOfficerDone.webp) | `FreeYearOfficerDone` | CON-11 | New |

## 12. Early release

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Officer: ask for early release](screens/AskEarly.webp) | `AskEarly` | CON-5a | New |
| [Officer: request sent](screens/AskSent.webp) | `AskSent` | CON-5a | New |
| [Manager: a request is waiting](screens/CAsked.webp) | `CAsked` | CON-5a | New |
| [Manager: answer the request](screens/AskAnswer.webp) | `AskAnswer` | CON-5a | New |
| [Released](screens/RelDone.webp) | `RelDone` | CON-5a | New |
| [Officer: told to keep waiting](screens/AskKept.webp) | `AskKept` | CON-5a | New |
| [Manager: release cover early](screens/RelNow.webp) | `RelNow` | CON-5a | Replaces Release |
| [Lines added later wait](screens/CAdded.webp) | `CAdded` | CON-5a, CON-4 | New |
| [Release only the added lines](screens/RelLines.webp) | `RelLines` | CON-5a | New |
| [Added lines released](screens/RelLinesDone.webp) | `RelLinesDone` | CON-5a | New |
| [Release early, from the client page](screens/RelCG.webp) | `RelCG` | CON-5a | New |
| [Client page: released early](screens/RelCGDone.webp) | `RelCGDone` | CON-5a | New |
| [Officer: ask early release from the client page](screens/AskCG.webp) | `AskCG` | CON-5a | New |
| [Officer: request sent, on the client page](screens/AskCGSent.webp) | `AskCGSent` | CON-5a | New |
| [Phone: answer an early release](screens/PhoneAnswer.webp) | `PhoneAnswer` | CON-5a | New |
| [Phone: released](screens/PhoneAnswered.webp) | `PhoneAnswered` | CON-5a | New |
| [Phone: keep waiting](screens/PhoneKept.webp) | `PhoneKept` | CON-5a | New |

## 13. Grace

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Give grace before cover ends](screens/Grace.webp) | `Grace` | CON-5a | Replaces GraceGive |
| [Grace given](screens/GraceDone.webp) | `GraceDone` | CON-5a | New |
| [Grace: already used once](screens/GraceUsed.webp) | `GraceUsed` | CON-5a | New |
| [Give grace after cover ended](screens/GraceEnded.webp) | `GraceEnded` | CON-5a | New |
| [Client page: in grace](screens/GraceEndedDone.webp) | `GraceEndedDone` | CON-5a | New |

## 14. Manager decisions

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Manager decisions of the month](screens/Decisions2.webp) | `Decisions2` | CON-5a | New |
| [Decisions: releases](screens/DecReleases.webp) | `DecReleases` | CON-5a | New |
| [Decisions: grace](screens/DecGrace.webp) | `DecGrace` | CON-5a | New |
| [Decisions: free cover](screens/DecFree.webp) | `DecFree` | CON-5a | New |
| [Decisions: an empty month](screens/DecEmpty.webp) | `DecEmpty` | CON-5a | New |

## 15. End early

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [End early: choose lines and date](screens/EndEarly.webp) | `EndEarly` | CON-5b | New |
| [End early: date before today](screens/EndBad.webp) | `EndBad` | CON-5b | New |
| [End early: done](screens/EndDone.webp) | `EndDone` | CON-5b | New |
| [Cancel a contract that never started](screens/CancelAgreed.webp) | `CancelAgreed` | CON-5b | New |
| [Contract cancelled](screens/CancelDone.webp) | `CancelDone` | CON-5b | New |

## 16. Renewals

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Renewals: yearly contracts](screens/RenYear.webp) | `RenYear` | CON-6 | Replaces Renewals |
| [Renewals: seen by an officer](screens/RenOfficer.webp) | `RenOfficer` | CON-6 | New |
| [Renewals: free first year](screens/RenFree.webp) | `RenFree` | CON-6 | Replaces RenewalsFree |
| [Renewals: cloud or free cover with an end date](screens/RenCloud.webp) | `RenCloud` | CON-6 | New |
| [Renewals: cloud and free, seen by an officer](screens/RenCloudOfficer.webp) | `RenCloudOfficer` | CON-6 | New |
| [Renewals: change an end date](screens/RenChange.webp) | `RenChange` | CON-6 | New |
| [Renew: several lines in one renewal](screens/RenS2.webp) | `RenS2` | CON-6 | Replaces Renew |
| [Renew: prices](screens/RenS3.webp) | `RenS3` | CON-6 | New |
| [Renew: line up the end date](screens/RenS4.webp) | `RenS4` | CON-6 | New |
| [Renew: check and save](screens/RenS5.webp) | `RenS5` | CON-6 | New |
| [Renew: a contract that has not ended](screens/RenS2D.webp) | `RenS2D` | CON-6 | New |
| [Renewal saved](screens/RenDone.webp) | `RenDone` | CON-6 | New |
| [Renew: someone else did it first](screens/RenTaken.webp) | `RenTaken` | CON-6 | New |
| [A contract after the free year](screens/RenFreeForm.webp) | `RenFreeForm` | CON-6 | New |
| [Not renewing, with a reason](screens/RenStop.webp) | `RenStop` | CON-6 | New |
| [Not renewing: an ended line](screens/RenStopPalm.webp) | `RenStopPalm` | CON-6 | New |
| [Taken off the renewals list](screens/RenStopped.webp) | `RenStopped` | CON-6 | New |

## 17. Add a site or product

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Add a site or product](screens/AddLines.webp) | `AddLines` | CON-4 | Replaces AddSite |
| [Add: a new site](screens/AddNewSite.webp) | `AddNewSite` | CON-4 | New |
| [Added: the new line waits](screens/AddedOk.webp) | `AddedOk` | CON-4 | Replaces Contract298Added |
| [Add: someone else changed it](screens/AddTaken.webp) | `AddTaken` | CON-4 | New |

## 18. SLA policies and support hours

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [SLA policies and support hours: not confirmed](screens/SlaList.webp) | `SlaList` | CON-7 | Replaces SLA |
| [SLA policies: seen by an officer](screens/SlaOfficer.webp) | `SlaOfficer` | CON-7 | New |
| [Edit a policy](screens/SlaEdit.webp) | `SlaEdit` | CON-7 | New |
| [Edit a policy: first reply too long](screens/SlaEditBad.webp) | `SlaEditBad` | CON-7 | New |
| [New policy](screens/SlaNew.webp) | `SlaNew` | CON-7 | New |
| [Confirm a policy](screens/SlaConfirm.webp) | `SlaConfirm` | CON-7 | New |
| [Policy confirmed](screens/SlaConfirmed.webp) | `SlaConfirmed` | CON-7 | New |
| [Edit support hours](screens/HoursEdit.webp) | `HoursEdit` | CON-7 | New |
| [Confirm support hours](screens/HoursConfirm.webp) | `HoursConfirm` | CON-7 | New |
| [Support hours confirmed](screens/HoursOk.webp) | `HoursOk` | CON-7 | New |
| [Archive a policy in use](screens/SlaArchive.webp) | `SlaArchive` | CON-7 | New |
| [Policy archived](screens/SlaArchived.webp) | `SlaArchived` | CON-7 | New |
| [Choose a policy on a contract](screens/SlaPick.webp) | `SlaPick` | CON-7 | New |
| [Contract with the Priority policy](screens/SlaPicked.webp) | `SlaPicked` | CON-7 | New |

## 19. Contracts dashboard

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Dashboard: manager](screens/DashMgr.webp) | `DashMgr` | CON-8 | Replaces Dashboard |
| [Dashboard: officer](screens/DashOfficer.webp) | `DashOfficer` | CON-8 | New |
| [Dashboard: a quiet day](screens/DashQuiet.webp) | `DashQuiet` | CON-8 | New |
| [Dashboard: an empty list](screens/DashNone.webp) | `DashNone` | CON-8 | New |
| [Dashboard: ending within 30 days](screens/DashEnding.webp) | `DashEnding` | CON-8 | New |
| [A deal with a follow-up due today](screens/DashDeal.webp) | `DashDeal` | CON-8 | New |
| [Phone: dashboard](screens/PhoneDash.webp) | `PhoneDash` | CON-8 | New |

## 20. Import

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Import: choose a file](screens/ImpStart.webp) | `ImpStart` | CON-9a | Replaces Import |
| [Import: errors in the preview](screens/ImpErrors.webp) | `ImpErrors` | CON-9a | New |
| [Import: check, with a similar client](screens/ImpPreview.webp) | `ImpPreview` | CON-9a | Replaces ImportPreview |
| [Import: rows that wait for a manager](screens/ImpOfficer.webp) | `ImpOfficer` | CON-9b | New |
| [Import: result](screens/ImpDone.webp) | `ImpDone` | CON-9b | Replaces ImportDone |
| [Import: result for an officer](screens/ImpDoneO.webp) | `ImpDoneO` | CON-9b | New |
| [Import: it failed, nothing saved](screens/ImpFailed.webp) | `ImpFailed` | CON-9b | New |

## 21. Move a duplicate client

| Screen | Id | Stories | New or replaces |
|---|---|---|---|
| [Duplicate client page (manager)](screens/DupPage.webp) | `DupPage` | CON-12 | New |
| [Duplicate client page (officer)](screens/DupPageOfficer.webp) | `DupPageOfficer` | CON-12 | New |
| [Move, layout A (chosen): choose in a window](screens/DupA.webp) | `DupA` | CON-12 | New |
| [Move, layout A: right client chosen](screens/DupAPicked.webp) | `DupAPicked` | CON-12 | New |
| [Move, layout B (not chosen): side by side page](screens/DupB.webp) | `DupB` | CON-12 | New |
| [Move: match the sites](screens/DupSites.webp) | `DupSites` | CON-12 | New |
| [Move: stopped, cover overlaps](screens/DupOverlap.webp) | `DupOverlap` | CON-12 | New |
| [Move: end one line first](screens/DupEnd.webp) | `DupEnd` | CON-12 | New |
| [Move: preview of what moves](screens/DupCheck.webp) | `DupCheck` | CON-12 | New |
| [Move: someone changed something](screens/DupTaken.webp) | `DupTaken` | CON-12 | New |
| [Move: done](screens/DupDone.webp) | `DupDone` | CON-12 | New |
| [The old client page leads to the right one](screens/DupOld.webp) | `DupOld` | CON-12 | New |
| [Searching the old name finds the right one](screens/DupSearch.webp) | `DupSearch` | CON-12 | New |
