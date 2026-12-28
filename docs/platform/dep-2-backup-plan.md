# DEP-2: backups, restore and alerts

**Status:** planned for later (owner, December 28, 2026). Not started. Story and gates: [deployment-phases.md](deployment-phases.md).

**Goal:** a lost disk, a mistake or a bad release never costs more than one day of work, and somebody is told when
something is wrong.

## Parts

Each part is its own pull request and is useful alone. Build them in this order.

| Part | What it does | Size | Done when |
|---|---|---|---|
| **DEP-2a Nightly backup** | A Windows scheduled task runs `backup.ps1` every night, and as soon as possible after a missed night. Nightly, monthly and release backups are counted apart: 30 nightly, 12 monthly and the last 10 release backups are kept, so many releases never push out a nightly one. Each backup is opened and read once after it is made | S | Two nights ran without anyone signed in to a terminal, and a broken backup file is reported as failed |
| **DEP-2b Restore onto a newer database** | `restore.ps1` restores into a new empty database, applies the migrations of the installed version and checks it. Only then does it switch over. The replaced database and documents are kept until the owner deletes them | M | A backup from an older release is restored over a newer database, and a restore that fails halfway leaves the running data as it was |
| **DEP-2c Alerts** | A phone message when the app is down, a backup was missed or failed, or the disk is nearly full. The check for "app down" and "backup missed" runs outside this PC, so it also works when the PC is off | S | Each alert was triggered on purpose and reached a phone |
| **DEP-2d Copy the PC cannot delete** | Each encrypted backup is also sent to a store where this PC may add files but not change or delete them for a set time | S | Deleting a copy from the PC is refused, and that copy can be restored |
| **DEP-2e Timed restore exercise** | Someone follows only the written steps and restores into a separate stack | S | The time is written in the runbook, with the date |

## Rules

- Nothing here changes application code or the database schema.
- Build and test in a separate stack with its own name, ports and folders, as was done for DEP-1. The scheduled task is installed on production only after that, with the owner's approval.
- Existing backups are never deleted by the change itself. The first clean-up under the new rule only lists what it would delete.
- Alerts and logs hold no names, amounts, addresses or keys: only what failed and when.
- New settings are registered with `tools/envreg.py add`.

## Decisions for the owner

| Question | Recommendation |
|---|---|
| Time of the nightly backup | 02:00, with a catch-up run when the PC was off |
| Who gets the alerts | The owner, and one more person for holidays |
| How alerts arrive | One outside monitoring service with a phone app. Compare current prices and limits when the part starts |
| Where the undeletable copy lives | Google Cloud Storage with a retention rule, in the same Google Cloud project that will hold the secrets. It needs billing |
| Where the backup passphrase is kept | In a password manager as well as on the PC |

## Until it is built

Run `deploy/prod/scripts/backup.ps1` by hand at least weekly and before every release, and check that it ends with
`Backup OK`. Every deploy also makes its own backup first.
