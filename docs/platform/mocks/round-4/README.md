# Round 4: Support Desk

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- A ticket opens full screen. Statuses: New, Open, Waiting, Resolved, Closed.
- **Not drawn:** a manager permanently deleting a file (TKT-6); "who contacted us" and cloud cover on a new ticket (TKT-1, TKT-2). The first step, choosing the client, is now the [search box](../round-1/README.md#client-search-box) (D-085); offering annual support beside paid hours (PAY-1).

## New and changed screens for M9 (approved December 30, 2026)

[Source](m9-new-screens.html): the accepted screens with the M9 changes applied. The list, and what is new in each, is in [m9-story-plans.md](../../m9-story-plans.md), section 6.

[Queue](screens-m9/queue.webp) · [New ticket](screens-m9/new-ticket.webp) · [Detail missing](screens-m9/new-unknown.webp) · [Ticket page](screens-m9/ticket.webp) · [Cover answers](screens-m9/cover-states.webp) · [Attach](screens-m9/attach.webp) · [Files](screens-m9/attached.webp) · [Delete a file](screens-m9/delete-file.webp) · [Notifications](screens-m9/notices.webp)

## New and changed screens for M10 (approved December 31, 2026)

[Source](m10-new-screens.html). What is new in each is in [m10-story-plans.md](../../m10-story-plans.md), section 6.

[Queue](screens-m10/queue.webp) · [Critical ticket](screens-m10/critical.webp) · [Set a price](screens-m10/price.webp) · [Annual support](screens-m10/annual.webp) · [Charge a critical job](screens-m10/charge-after.webp) · [Something is missing](screens-m10/close-blocked.webp) · [End a session](screens-m10/end-session.webp) · [Price of one hour](screens-m10/paid-rate.webp)

## Support Desk · The queue

| Screen | Id | Stories |
|---|---|---|
| [My tickets](screens/Queue.webp) | `Queue` | TKT-3 |
| [Unassigned](screens/QueueUn.webp) | `QueueUn` | TKT-3 |
| [All open tickets](screens/QueueAll.webp) | `QueueAll` | TKT-3 |
| [Waiting for client](screens/QueueWait.webp) | `QueueWait` | TKT-3 |
| [Overdue](screens/QueueOver.webp) | `QueueOver` | TKT-3 |
| [Resolved and closed](screens/QueueDone.webp) | `QueueDone` | TKT-3 |
| [Notifications](screens/QueueMentions.webp) | `QueueMentions` | TKT-7 |
| [Assign a ticket](screens/Assign.webp) | `Assign` | TKT-3, TKT-4 |
| [Nothing assigned](screens/QueueEmpty.webp) | `QueueEmpty` | TKT-3 |

## Support Desk · Log a call

| Screen | Id | Stories |
|---|---|---|
| [Who is calling](screens/NewCall.webp) (changed by D-085) | `NewCall` | CLI-1, TKT-1, TKT-2 |
| [Covered: start](screens/NewCovered.webp) | `NewCovered` | TKT-1, TKT-2 |
| [Not covered](screens/NewNot.webp) | `NewNot` | TKT-1, TKT-2 |
| [Unknown site](screens/NewUnknown.webp) | `NewUnknown` | TKT-1, TKT-2 |

## Support Desk · The ticket page

| Screen | Id | Stories |
|---|---|---|
| [in progress](screens/TWork.webp) | `TWork` | TKT-4, TKT-2, SLA-1 |
| [Connection details opened](screens/TConn.webp) | `TConn` | TKT-4, SYS-4 |
| [Waiting: clock paused](screens/TWait.webp) | `TWait` | TKT-4, SLA-2 |
| [Start a session](screens/StartSession42.webp) | `StartSession42` | OPS-1 |

## Support Desk · Ticket life: New, Open, Waiting, Resolved, Closed

| Screen | Id | Stories |
|---|---|---|
| [New: nobody owns it](screens/TNew.webp) | `TNew` | TKT-4 |
| [Open: taken](screens/TTaken.webp) | `TTaken` | TKT-4 |
| [Wait: say why](screens/WaitPick.webp) | `WaitPick` | TKT-4, SLA-2 |
| [Waiting: clock paused](screens/TPaused.webp) | `TPaused` | TKT-4, SLA-2 |
| [Resolve with a note](screens/ResolvePick.webp) | `ResolvePick` | TKT-4 |
| [Resolved: closes in 3 days](screens/TResolved.webp) | `TResolved` | TKT-4 |
| [Reopened by the client](screens/TReopened.webp) | `TReopened` | TKT-4 |
| [Closed](screens/TClosedNow.webp) | `TClosedNow` | TKT-4 |
| [Closed by itself](screens/TClosed.webp) | `TClosed` | TKT-4 |

## Support Desk · Closing for another reason

| Screen | Id | Stories |
|---|---|---|
| [Close: pick a reason](screens/ClosePick.webp) | `ClosePick` | TKT-4 |
| [Closed: not our work](screens/TNotOurs.webp) | `TNotOurs` | TKT-4 |
| [A second ticket for the same fault](screens/TDupOpen.webp) | `TDupOpen` | TKT-4 |
| [Pick the first ticket](screens/DupPick.webp) | `DupPick` | TKT-4 |
| [Closed as duplicate](screens/TDup.webp) | `TDup` | TKT-4 |

## Support Desk · The discussion thread

| Screen | Id | Stories |
|---|---|---|
| [Reply copied](screens/TCopied.webp) | `TCopied` | TKT-5 |
| [Marked as sent](screens/TSentReply.webp) | `TSentReply` | TKT-5 |
| [Log what the client said](screens/TLog.webp) | `TLog` | TKT-5 |
| [Logged](screens/TLogged.webp) | `TLogged` | TKT-5 |
| [Attach a file](screens/Attach.webp) | `Attach` | TKT-6 |
| [File in the thread](screens/TAttached.webp) | `TAttached` | TKT-6 |

## Support Desk · Team discussion

| Screen | Id | Stories |
|---|---|---|
| [The team tab](screens/TNote.webp) | `TNote` | TKT-5, TKT-7 |
| [Mention a colleague](screens/TMention.webp) | `TMention` | TKT-5, TKT-7 |
| [Write the comment](screens/TMentioned.webp) | `TMentioned` | TKT-5, TKT-7 |
| [Posted](screens/TPosted.webp) | `TPosted` | TKT-5, TKT-7 |

## Support Desk · Not covered: price, acceptance, payment

| Screen | Id | Stories |
|---|---|---|
| [Price needed](screens/TPrice.webp) | `TPrice` | PAY-1 |
| [Set the price](screens/SetPrice.webp) | `SetPrice` | PAY-1 |
| [Waiting for their answer](screens/TSent.webp) | `TSent` | PAY-1 |
| [Record acceptance](screens/Accept.webp) | `Accept` | PAY-1 |
| [Waiting for payment](screens/TAccepted.webp) | `TAccepted` | PAY-1 |
| [Ask a manager instead](screens/AskRelease.webp) | `AskRelease` | PAY-2, CON-5 |
| [Paid: may start](screens/TPaid44.webp) | `TPaid44` | PAY-1 |
| [Start a session](screens/StartSession44.webp) | `StartSession44` | PAY-1, OPS-1 |
| [Another price waiting](screens/TSentHL.webp) | `TSentHL` | PAY-1 |

## Support Desk · Exceptions

| Screen | Id | Stories |
|---|---|---|
| [not covered](screens/TCritical.webp) | `TCritical` | PAY-2 |
| [Start a session](screens/StartSession45.webp) | `StartSession45` | PAY-2, OPS-1 |
| [Trusted client](screens/TTrusted.webp) | `TTrusted` | PAY-2 |
| [Site not known](screens/TUnknown.webp) | `TUnknown` | TKT-1, TKT-2 |
| [Link the site](screens/LinkSite.webp) | `LinkSite` | TKT-2 |
| [checked again](screens/TLinked.webp) | `TLinked` | TKT-2 |
| [Wrong product](screens/ChangeProd.webp) | `ChangeProd` | TKT-2 |
| [history kept](screens/TChanged.webp) | `TChanged` | TKT-2 |
| [Ask for release](screens/AskRelease39.webp) | `AskRelease39` | PAY-2, CON-5 |

## Support Desk · Remote session and paid hours

| Screen | Id | Stories |
|---|---|---|
| [ready](screens/TPaid.webp) | `TPaid` | OPS-1 |
| [Start a session](screens/StartSession.webp) | `StartSession` | OPS-1 |
| [Hours running out](screens/TSession.webp) | `TSession` | OPS-1 |
| [Ask for more](screens/AskHours.webp) | `AskHours` | PAY-1 |
| [Waiting for their answer](screens/TAsked.webp) | `TAsked` | PAY-1 |
| [End and record the version](screens/EndSession.webp) | `EndSession` | OPS-1, OPS-2, SYS-3 |
| [Session saved](screens/TEnded.webp) | `TEnded` | OPS-1 |

## Support Desk · Shared fault

| Screen | Id | Stories |
|---|---|---|
| [Start from a ticket](screens/DeclareInc.webp) | `DeclareInc` | OPS-3 |
| [Shared faults](screens/Incidents.webp) | `Incidents` | OPS-3 |
| [five tickets](screens/Incident.webp) | `Incident` | OPS-3 |
| [Update all clients](screens/SendAll.webp) | `SendAll` | OPS-3 |
| [Cause report](screens/Report.webp) | `Report` | OPS-3 |

## Support Desk · Manager

| Screen | Id | Stories |
|---|---|---|
| [Decisions and unpaid](screens/Decisions.webp) | `Decisions` | PAY-2 |
| [The ticket waiting](screens/TLotus.webp) | `TLotus` | PAY-2 |
| [Release decision](screens/Decide.webp) | `Decide` | PAY-2, CON-5 |
| [Released](screens/TReleased.webp) | `TReleased` | PAY-2 |
| [Payment reversed](screens/TReversed.webp) | `TReversed` | PAY-2, BIL-3 |
| [Decide what happens](screens/DecideRev.webp) | `DecideRev` | PAY-2, BIL-3 |
| [Waive a charge](screens/Waive.webp) | `Waive` | PAY-2 |
| [Trusted clients](screens/Trusted.webp) | `Trusted` | PAY-2 |
| [Change a limit](screens/Limit.webp) | `Limit` | PAY-2 |

## Support Desk · On a phone

| Screen | Id | Stories |
|---|---|---|
| [Read the queue](screens/PhoneQueue.webp) | `PhoneQueue` | TKT-3 |
| [Read a ticket](screens/PhoneTicket.webp) | `PhoneTicket` | TKT-4 |
| [Add a note](screens/PhoneNote.webp) | `PhoneNote` | TKT-5 |
| [Assign](screens/PhoneAssign.webp) | `PhoneAssign` | TKT-4 |
| [Approve](screens/PhoneApprove.webp) | `PhoneApprove` | PAY-2 |
| [Approved](screens/PhoneReleased.webp) | `PhoneReleased` | PAY-2 |

## Settings and new ticket

| Screen | Id | Stories |
|---|---|---|
| [New ticket in the free year](screens/NewFree.webp) | `NewFree` | TKT-1, TKT-2, CON-11 |
