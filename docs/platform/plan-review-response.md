# Response to the two plan reviews

**Date:** December 23, 2026. Review A is the short one, Review B the long one. Claims about HRFlow were checked against the code.

## Where the reviewers disagreed

| Topic | A | B | Outcome |
|---|---|---|---|
| Merge Contracts and Support | Merge | Keep separate | **Merged**, by the owner on December 23, 2026, after first keeping them separate. One service and database, two apps on the home page |
| New service in the cloud | Cloud Run from day one | On the VM first | **Cloud Run when the cloud stage starts.** Containers on one VM share its identity and fail together. Until then, local machines |

## Accepted

| Comment | From | Why |
|---|---|---|
| One invoice per agreement fails for mid-year sites, instalments and extra hours | Both | Correct: it contradicted our own rules. Agreement, entitlement and billing request are now separate |
| Save commands before sending them | B | A crash after acceptance would have lost the invoice silently |
| Sibling subdomains are the same site to a browser | Both | Draft 1 overstated the protection. HRFlow's check covers writes only and lets a missing `Origin` through |
| Use the standard OAuth flow and keep tokens out of the browser | Both | Draft 1 described its own variation |
| Record versions, parked messages, resend everything | Both | Needed for late events and for restoring one app |
| Agreement number as a temporary invoice number | B | Could be sent to a client by mistake. Now `DRAFT-<n>`, and sending is blocked |
| Separate coverage, authorisation and billing | B | Makes "started but unpaid" clear and countable |
| Deadlines and an owner for work started before payment | B | Otherwise it is forgotten |
| How requests arrive and replies leave was missing | A | Largest functional gap in draft 1 |
| SLA clock rules, time zone per site | Both | Cheap now |
| Several systems per site; versions found on inspection | B | Real sites have both |
| Major incident across clients | B | One fault, many tickets |
| Restricted, logged access to connection details | A | A map into client hospitals |
| Purge conflicts with file versions and backups | A | True; the backup period is now stated |
| Recovery targets, rehearsals, independent alerts, isolated backups | Both | Moved to the deployment plan |
| Smaller phase 1; site systems earlier; portal separate from chat | Both | Phases changed |

## Accepted in a lighter form

| Comment | From | What we do |
|---|---|---|
| Token of 15 to 30 minutes | B | 1 hour stays (owner's choice, which B allows). Sessions can be ended at once from HRFlow |
| "Work now, collect later" for on-demand | A | Only for clients a manager marks as trusted, with a limit. Accepted by the owner |
| Component-level inventory of each installation | B | One record per installation, version and environment. Parts can be added later |
| Nullable official invoice number | B | `DRAFT-<n>` gives the same safety without changing every Finance screen |
| Infrastructure as code | Both | From the cloud stage, not for the laptop |
| Operations dashboard | B | Alerts and three lists first (parked messages, daily check, unpaid work) |

## Not now

| Comment | From | Why |
|---|---|---|
| Reporting database with historical costs | B | No report needs it yet, and it would copy salary-related data out of HRFlow |
| Safety or complaint flag | Both | The owner confirmed that no formal procedure is needed |
| Egyptian data protection law | A | Left out of these plans by the owner, December 23, 2026 |
| Tamper-evident audit | A | Audit rows cannot be changed by the app. Chained signatures wait until a client or regulator asks |

## Found while checking, in neither review

- The repository is public and the production PC is its GitHub runner.
- Production HRFlow listens on every network interface without HTTPS.
- One report in HRFlow writes data on a GET request.

Actions are in [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md), section 5, and in the architecture plan.
