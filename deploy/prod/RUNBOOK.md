# HRFlow Production Runbook (local Docker deployment)

Host folder (never committed): `D:/services/hrflow-prod/` containing `.env`, `data/documents`, `data/logs`, `backups/`.
Database lives in the Docker named volume `hrflow-prod_pgdata` (use backups, not file copies).
The app container is read-only: uploaded files (Finance and HR) are stored under the unified files root `HRFLOW_FILES_ROOT` (`/data/documents` in the container, backed by `D:/services/hrflow-prod/data/documents` on the host). All stored references are relative to this root (e.g. `finance/2026/bills/...`, `hr/salary-payment-docs/...`).

## Where things live
Configuration is a single file, `D:/services/hrflow-prod/.env` (template: `.env.prod.example` in the repo root). `docker-compose.yml` passes every setting to the containers; only values that describe the container itself are fixed there. Apply a change with `$C up -d` (add `--build` after a code change).

| What | Host (disk) | Inside the container |
|---|---|---|
| Uploaded files (HR + Finance) | `${HRFLOW_DATA_DIR}/documents` | `/data/documents` (`HRFLOW_FILES_ROOT`, fixed) |
| Logs | `${HRFLOW_DATA_DIR}/logs` | `/data/logs` |
| Secret files (Google service account key `google-credentials.json`) | `${HRFLOW_DATA_DIR}/secrets` | `/run/secrets` (read-only) |
| Extra fonts for PDFs (Tahoma) | `${HRFLOW_DATA_DIR}/fonts` (copy `tahoma.ttf` and `tahomabd.ttf` from `C:\Windows\Fonts`; licensed Microsoft fonts, never committed) | `/usr/local/share/fonts/hrflow` (read-only) |
| Invoice template | in git: `docs/templates/` | baked into the image at `/app/templates/` (change it with a new release) |
| Database | Docker volume `hrflow-prod_pgdata` | PostgreSQL service |

`HRFLOW_FILES_ROOT` is a container path and is not set in the host `.env`; to move the files, change `HRFLOW_DATA_DIR` (and move the folders first). Inside `documents/`: `employees/`, `Company Documents/`, `finance_bills/`, `finance_attachments/`, `_meta/`. The database stores paths relative to this root, so never rename or move files inside it by hand (the one-time renaming job below is the only exception).

All commands run from the repo root of a checkout of `main`. (The automatic deploy builds from the runner's own checkout of the release tag, `D:/services/actions-runner/_work/hrflow/hrflow`; nothing in the stack depends on any other folder or branch.)

```bash
C="docker compose --env-file D:/services/hrflow-prod/.env -f deploy/prod/docker-compose.yml"
```

## First install
1. Copy `.env.prod.example` (repo root) to `D:/services/hrflow-prod/.env`; create `D:/services/hrflow-prod/data/secrets/` (put `google-credentials.json` there if Drive or Sheets export is used); fill `SECRET_KEY`, both Postgres passwords (letters/digits only), `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY`, `BACKUP_PASSPHRASE`. Save `BACKUP_PASSPHRASE` and `TOKEN_ENCRYPTION_KEY` in a password manager.
2. In Google Cloud Console the OAuth client must be a **Web application** whose consent screen is **Internal** (an External app in Testing makes refresh tokens expire after 7 days). Add `http://localhost/api/auth/google/callback` (and, with the tunnel, `https://<public hostname>/api/auth/google/callback`) to its Authorized redirect URIs, and copy its secret into `GOOGLE_OAUTH_CLIENT_SECRET`. The public URL must be on port 80/443 (nginx passes the host without the port). Generate the encryption key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
3. `$C build`, then `$C run --rm migrate` (creates the tables), then `$C up -d`.
4. Create the first admin: `docker exec hrflow-prod-app-1 python scripts/bootstrap_admin.py --email you@voyance.health`.
5. Browse to `http://localhost` (always `localhost`; the secure session cookie is not accepted on other hostnames over HTTP, and Safari does not accept it at all).

## Upgrade
1. Run `deploy/prod/scripts/backup.ps1`.
2. `git pull` / checkout the release, set `HRFLOW_VERSION` in `.env` (e.g. the commit hash), `$C build`.
3. `$C stop app`, `$C run --rm migrate`, `$C up -d`. The app never changes the database when it starts, and `/api/health` answers 503 while a migration is waiting.
4. Check `$C ps` (all healthy) and `http://localhost/api/health`.
Rollback: set `HRFLOW_VERSION` to the previous tag and `$C up -d --no-build`. The database stays as it is, also when a migration changed it. Use the compose file of `main`: releases up to v1.4.17 migrate when started with their own compose file, and then refuse a newer database.

## Backup / restore
- `powershell deploy/prod/scripts/backup.ps1` - encrypted (AES-256, PBKDF2) dump + documents to `BACKUP_LOCAL_DIR` and, if set, `BACKUP_DRIVE_DIR` (point it at a Google Drive for Desktop folder). Schedule it nightly with Windows Task Scheduler.
- `powershell deploy/prod/scripts/backup-files-clone.ps1` - unencrypted additive one-way clone of the unified files root to `FILES_CLONE_DIR` (Google Drive for Desktop synced folder). Never deletes files from the clone even if removed from the app. Schedule hourly or nightly.
- `powershell deploy/prod/scripts/restore.ps1 -File <backup.enc>` - destructive; replaces DB and documents.
- Restore drill verified on 2026-10-16 (data deleted, restored, health OK). Repeat after any change to the scripts.
- Losing `BACKUP_PASSPHRASE` makes all backups unreadable.
- Once the Support service is deployed, a restore has more steps, and the first one comes **before** `restore.ps1`: "Restore with the Support service: its copies" below.

### Restore with the Support service: its copies
**Only once the Support service is deployed.** Until then skip this section.

Support keeps copies of HRFlow's products, staff and public holidays, each with HRFlow's version number. After a restore HRFlow counts from lower numbers, so Support would take new changes for old ones and ignore them. One command puts this right. It must run while HRFlow sends nothing: a message from before the restore that arrives late carries a high number and would block new changes again.

`<support>` is the compose command of the Support service, like `$C` for HRFlow. `<worker>` is the HRFlow service that delivers messages (`python -m platform_link.worker`).

1. Before the restore, stop HRFlow's pages and its delivery: `$C stop web <worker>`.
2. Restore HRFlow with `restore.ps1`. **At its end the script starts everything again, also `web` and `<worker>`.** Stop them at once: `$C stop web <worker>`. Leave `app` running, Support reads from it. Check with `$C ps` that `app` is healthy and that `web` and `<worker>` are not running.
3. End the deliveries that Support is still working on: `<support> restart support`. Wait until `<support> ps` shows it healthy.
4. Run `<support> exec support python -m app.snapshot --after-restore`. Support forgets the versions it holds, reads everything from HRFlow again, and checks every Support sign-in with HRFlow at its next request. Some people may have to sign in again. Nothing is deleted.
5. Read the output with the table below. It holds ids and counts only. Go on only when the exit code is 0 (`$LASTEXITCODE`), or when a developer has looked at the records that were not stored.
6. Start HRFlow again: `$C up -d`.

| Output | Meaning and what to do |
|---|---|
| `products: 120 stored, 0 kept because Support holds a newer version` | Good. After a restore the second number must be 0. In an ordinary run a few kept ones are normal: they changed while the command ran |
| `... changed by a message during this run` | HRFlow's delivery was still running. Do not start `web` or `<worker>`. Find out what still sends (`$C ps`), stop it, and do steps 3 to 5 again, with `--after-restore` |
| `... only in Support, please check` | Support has these records and HRFlow does not. After a restore they were usually added after the backup. Add them again in HRFlow when they are still needed; that makes a new record with a new id. The old copy stays in Support |
| `... not stored, ask a developer` | These records are not up to date in Support. All others are |
| `Stopped. ...` | The reason follows. What was stored stays. Solve it and start the same command again, before step 6 |

The exit code is 0 when everything HRFlow sent was stored and, after a restore, no message came in between; else 1.

To fill an empty copy or to repair a damaged one, without a restore, run the same command without `--after-restore`. Nothing has to be stopped for that. Name `products`, `staff` or `holidays` to read only those. Use `--after-restore` only after a restore: it also makes every Support sign-in ask HRFlow again. After a restore of Support's own database, the ordinary command brings these copies up to date.

## Operations
- Logs: `D:/services/hrflow-prod/data/logs/hrflow.log`, `$C logs -f app`.
- Rotate `SECRET_KEY`: edit `.env`, `$C up -d` (all users must sign in again).
- Rotate `TOKEN_ENCRYPTION_KEY`: put the new key first, comma-separated, before the old one (`NEW,OLD`), `$C up -d`; remove the old key once no session older than `SESSION_MAX_AGE_DAYS` can remain. Removing it earlier makes those stored tokens unreadable, which signs those users out.
- Sign everyone out without touching secrets: `UPDATE auth_sessions SET revoked_at = now(), refresh_token_enc = NULL WHERE revoked_at IS NULL;`. Sessions are listed in `auth_sessions` (no token is readable without `TOKEN_ENCRYPTION_KEY`).
- Data integrity check (read-only): `$C exec app python scripts/audit_db_integrity.py`. Run it once a month and after any hand fix in the database; expect `No findings.` It reports stored balances, invoice and bill statuses that no longer match their ledger and payments, payments without a ledger row, orphans and bad dates.
- Stop: `$C down` (data is kept). **Never** run `down -v` in production: it deletes the database volume.
- Windows: set Docker Desktop to start at sign-in and keep the PC from sleeping.

## Testing a release on a copy of production (local)
Before a release, run `main` (for a hotfix: its branch) from your dev checkout against a private copy of the production database and files with `deploy/local/prod-copy.ps1`. Production is only read, never written.

One command does the whole setup for any clone or worktree (local settings, packages, data copy, backend, frontend):

```powershell
.\deploy\local\rehearse.ps1                        # this working copy
.\deploy\local\rehearse.ps1 -Repo <other copy>     # another one; -SkipRefresh keeps the data already copied
.\deploy\local\rehearse.ps1 -Cleanup               # remove the data copy
```

The steps one by one:

```powershell
.\deploy\local\prod-copy.ps1 refresh   # dump prod, restore into hrflow-local-pg (127.0.0.1:5434), revoke copied sessions, alembic upgrade head, mirror documents
.\deploy\local\prod-copy.ps1 run       # backend on http://127.0.0.1:5000 using the copy; then start the frontend as usual
.\deploy\local\prod-copy.ps1 status    # what the copy is and when it was taken
.\deploy\local\prod-copy.ps1 reset     # remove the container and database (-IncludeFiles also deletes the files copy)
```
- `refresh` replaces the previous copy completely. Its migration step runs this checkout's Alembic files on production data, so a migration that would fail in the next deploy fails here first.
- `run` leaves `.env` unchanged and overrides only for that process: database, `HRFLOW_FILES_ROOT` (`D:/services/hrflow-local/documents`), session cookie name (`hrflow_prodcopy_session`, so it does not clash with production's cookie on `localhost`), and blanks `SPREADSHEET_ID` and `DRIVE_ROOT_FOLDER_ID` so nothing is exported to the real Sheet or Drive.
- Copied sessions are revoked, so sign in again; your production user exists in the copy.
- The copy holds real personal and financial data. It stays in `D:/services/hrflow-local/` on this PC, outside the repository; `reset -IncludeFiles` when you no longer need it.
- Never point a development backend at the production database (the `5433` proxy): the app's migrations and seeding would run on production.

## Moving the files root
All stored file references in HRFlow are root-relative POSIX paths. Moving the files root to another drive or volume requires zero database updates:
1. Stop the application stack:
   ```bash
   $C down
   ```
2. Copy files recursively to the new host folder:
   ```powershell
   robocopy D:\services\hrflow-prod\data\documents E:\hrflow-files /E /COPY:DAT
   ```
3. Update `HRFLOW_DATA_DIR` in `D:/services/hrflow-prod/.env` (or override `HRFLOW_FILES_ROOT`).
4. Restart the stack:
   ```bash
   $C up -d
   ```
5. Check health: browse to `http://localhost/api/health` and verify document downloads.

## Renaming existing files to the document names (DOC-ID-1, one-time)
New uploads already get the readable names (cheque, statement, sales invoice, bill ID, subscription documents). This one-time job renames the files uploaded before that, and updates each stored reference. It is the only supported way to rename files inside the files root: never rename or move them by hand. The tool is `scripts/migrate_file_layout.py` (dry run by default; `--apply` writes). Per file it copies, checks the SHA-256 of the copy, updates the reference, then removes the old file. It never overwrites (a name clash gets `_2`), skips files already at their new name, and can be re-run safely.

What it renames: bill files (to the BILL ID; a draft keeps `bill-<id>__vendor` until it has one), cheque scans, bank statements, sales invoice scans, and (with `--only subscriptions`) subscription charge documents, duplicate bill copies of those and the old `SUB-<id>-...` bill numbers. Salary payment documents keep their stored name.

Prerequisites: the release with DOC-ID-1 slices 1 to 6 is deployed and healthy (its migrations 0084 and 0085 ran at start); nobody is using the app during the apply.

**The script is not inside the app image** (the image holds `be/` only), so it is run in a one-off container with `scripts/` mounted read-only from the checkout. `--entrypoint python` is required: the image's own entrypoint would run migrations and start a second API instead of the script. Run from the repo root of a checkout of `main` (same `$C` as above). Not yet run against production: do step 1 first. The running image must be the release (a release older than slice 5 fails with `cannot import name 'subscription_docs'`): deploy it before step 3.

1. **Rehearse on the copy** (local, never touches production): `.\deploy\local\prod-copy.ps1 refresh` (runs this checkout's migrations on a copy of production), then `.\deploy\local\prod-copy.ps1 migrate-files` (dry run on the copy; read the report in `D:\services\hrflow-local\documents\_meta\migrations`), then `migrate-files -Apply` and `migrate-files -Apply -Only subscriptions`. Open a few bills, cheques, statements and invoices in a `prod-copy.ps1 run` session to confirm the documents still open. Production is only read.
2. **Back up**: `powershell deploy/prod/scripts/backup.ps1`, and let `backup-files-clone.ps1` finish. Keep the backup until the check in step 6 passes.
3. **Dry run on production** (writes only the report CSV, no file or database change):
   ```bash
   $C run --rm --no-deps --entrypoint python -v "$(pwd)/scripts:/app/ops:ro" -e PYTHONPATH=/app app /app/ops/migrate_file_layout.py -v
   ```
   The report is written to `D:/services/hrflow-prod/data/documents/_meta/migrations/<time>_dryrun_migration.csv` and the summary is printed. Read the CSV: every row shows `old_ref`, `new_ref` and a status. Expect `dry_run_pending` for files to rename and `already_migrated` for the rest. Look at each `error`, `missing_disk_file` (a database row whose file is not on disk: nothing is changed for it) and `orphan_disk_file` (a file no row points to: never deleted). Run the same with `--only subscriptions` and read that report too. Continue only when the lists are as expected.
4. **Stop the app** so nothing is uploaded meanwhile (the database and the files stay): `$C stop app web`. Keep the database running (`$C up -d postgres`).
5. **Apply**, main pass first, then subscriptions:
   ```bash
   $C run --rm --no-deps --entrypoint python -v "$(pwd)/scripts:/app/ops:ro" -e PYTHONPATH=/app app /app/ops/migrate_file_layout.py --apply -v
   $C run --rm --no-deps --entrypoint python -v "$(pwd)/scripts:/app/ops:ro" -e PYTHONPATH=/app app /app/ops/migrate_file_layout.py --apply --only subscriptions -v
   ```
   Each run writes `<time>_apply_migration.csv` next to the dry-run reports. Summary expectations: `migrated` for the renamed files, no `error`. A run that stops half way is safe to repeat (renamed files show `already_migrated`). Then `$C up -d`.
6. **Check**: `$C ps` healthy; `http://localhost/api/health`; `$C exec app python scripts/audit_db_integrity.py` shows `No findings.`; open a bill, a cheque, a statement, an invoice and a subscription charge document; check that the new names look right under `data/documents/finance/<year>/...`. A second dry run must show nothing left to rename.
7. **Google Drive clone**: `backup-files-clone.ps1` is additive and never deletes, so the clone keeps the old names beside the new ones. This is expected; remove old names from the clone by hand only after you are satisfied.

Roll back: if the check fails, restore the step 2 backup with `restore.ps1` (it replaces both the database and the documents). Do not restore only one of them: references and files must come from the same backup.

## Labelling one year's bills Taxable / Non-taxable (D-065, one-time)
Existing bills have no tax status. `scripts/label_bill_tax_status.py` fills one year from a spreadsheet. Only EGP bills have a tax status. It needs the release with migration 0086 to be deployed. It only fills bills that have no value, only bills dated in `--year`, records each change in the activity log, changes nothing if any row is wrong, and is safe to repeat. The spreadsheet holds financial data: keep it outside the repository.

Like the file renaming above, it runs in a one-off container (`$C` as above, from a checkout of `main`); `/work` is a folder on this PC for the file:

```bash
mkdir -p D:/services/hrflow-prod/labels
RUN='run --rm --no-deps --entrypoint python -e PYTHONPATH=/app'
# 1. Write the list of the year's bills (void bills are left out)
$C $RUN -v "$(pwd)/scripts:/app/ops:ro" -v "D:/services/hrflow-prod/labels:/work" app /app/ops/label_bill_tax_status.py export --year 2025 --file /work/bills-2025.csv
# 2. Fill the tax_status column (Taxable, Non-taxable, ضريبي, غير ضريبي; empty = leave it) and save as CSV UTF-8
# 3. Dry run: counts and every row that would be refused or kept
$C $RUN -v "$(pwd)/scripts:/app/ops:ro" -v "D:/services/hrflow-prod/labels:/work" app /app/ops/label_bill_tax_status.py apply --year 2025 --file /work/bills-2025.csv
# 4. Back up (scripts/backup.ps1), then write
$C $RUN -v "$(pwd)/scripts:/app/ops:ro" -v "D:/services/hrflow-prod/labels:/work" app /app/ops/label_bill_tax_status.py apply --year 2025 --file /work/bills-2025.csv --apply --by you@company.com
```

To rehearse first, run the same script against the local copy of production (`deploy/local/prod-copy.ps1 refresh`). A wrong value applied by mistake is corrected on the bill itself (the tool never overwrites).

## Adding the Cloudflare Tunnel later
Run `cloudflared` pointing at `http://web:80` on the `internal` network, add the public https hostname to the OAuth client origins and to `ALLOWED_ORIGINS`. Cloudflare terminates HTTPS; nginx honours `X-Forwarded-Proto`.


## Releases and automatic deploy
Production updates itself from release tags on the `production` branch. `main` is for development and never deploys by itself. The rules are in `AGENTS.md`, "Branches and Releases" (D-090).

| You want | Run | Contains |
|---|---|---|
| A hotfix, after its pull request into `production` is merged | `gh workflow run release.yml -f type=hotfix` | The last release plus the fix; nothing else from `main` |
| A normal release | `gh workflow run release.yml -f type=release -f bump=minor` (or `major`) | Everything on `main` |
| A normal release of a commit you tested earlier | the same with `-f commit=<sha>` | `main` up to that commit |
| Only a preview | add `-f dry_run=true` | Changes nothing |

Or GitHub > Actions > Release > Run workflow, on the `main` branch. Follow it with `gh run watch`.

1. **Release** works out the version and refuses what is not allowed: nothing new to release, or a hotfix on `production` that was not merged back into `main`.
2. It waits for the three required checks on that commit. If no CI run exists after 2 minutes, it starts **Finance UX CI** itself. When a newer merge cancelled the checks of the commit, start Release again or choose a commit whose checks are green.
3. It creates the tag and moves `production` to it in one step, and starts **Deploy production**.
4. **Deploy production** refuses a tag that is not on `production` or whose checks are not green. Then the self-hosted runner on this PC runs `deploy/prod/scripts/deploy.ps1`: encrypted backup, build the new images (the old version keeps running), stop the app, apply the database migrations as their own step, start the new version, wait for `http://localhost/api/health` (which also checks the database). If any of these fails, it starts the previous version again on the database as it is, and the workflow fails. Nothing entered before the deploy is lost.
5. On success `HRFLOW_VERSION` in `D:/services/hrflow-prod/.env` is set to the deployed tag. That is the version that runs; `production` is the last release, also when its deployment failed.
6. **After a hotfix, merge `production` back into `main`** with a merge commit. The commands are in the summary of the Release run.

**The first hotfix after v1.4.17** is special: that version has no migration step of its own, so the deploy takes the scripts and the compose file from `main`. This was built for rolling back. Try the hotfix first with `deploy/local/prod-copy.ps1`.

**Branch protection:** `production` requires the three checks and refuses forced pushes and deletion, also for administrators. After the first normal release, add the Support checks that `main` requires; v1.4.17 does not have them yet.

### Database migrations in a release
Migrations ship inside the release: the Alembic files in `be/migrations/versions/` are part of the tagged commit, and `deploy.ps1` runs them once per deploy, after the backup and while the app is stopped (the `migrate` service in `docker-compose.yml`). They run in one transaction: when one fails, the database is exactly as it was. Starting the app never changes the schema. You do not run anything by hand.

Rules for a change that needs a migration:
- Add the Alembic file in the same PR as the code that needs it, with a `down_revision` that is the current head (`alembic heads` must show exactly one head), a working `downgrade`, and a test that upgrades and downgrades it.
- It must work with the previous release: only add (tables, nullable columns or columns with a server default). Drop or rename in a later release, when no version we may return to needs the old part. After a rollback the old code runs on the new schema.
- Do not leave the single transaction (no `autocommit_block`), or a failed migration can no longer be undone by itself.

Roll back to an older release: GitHub > Actions > Deploy production > Run workflow > enter the old tag (e.g. `v1.4.17`). The newer database is kept. Only a version whose code still works with it can run, so prefer the release just before the current one. Tags that are not final versions, such as `v1.5.0-rc.1`, are never deployed.

### If the rollback fails
The workflow ends with "The rollback did not become healthy either". Users cannot work, but no data is lost.

1. Read the app log at the end of the workflow output, or `$C logs --tail 100 app`.
2. If the log points to Docker, disk space or memory, fix that and run `$C up -d --no-build` with `HRFLOW_VERSION` in `.env` at the previous version.
3. If the old code cannot work with the new schema, the best fix is usually a corrected release: it keeps all data.
4. Last resort: restore the backup taken at the start of that deploy with `scripts/restore.ps1 -File <backup>`. Everything entered after it is lost, so take a new backup first.

### The deploy runner
The runner (`D:/services/actions-runner`, name `hrflow-prod-pc`, label `hrflow-prod`) is the only thing that deploys; test workflows run on GitHub's own machines.

- **Preferred: a Windows service that starts at boot.** Run `deploy/prod/scripts/install-runner-service.ps1` once, from an elevated PowerShell, started as `powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy\prod\scripts\install-runner-service.ps1 -Token <token>` (Windows blocks scripts by default; this bypasses that for the one run only; try `-DryRun` first). The runner then starts when Windows boots, has no window, survives sign-out and is restarted by Windows if it crashes. It runs as your Windows account so it can reach Docker.
- **Docker Desktop still has to be running.** It only runs inside a signed-in session, so keep it set to start at sign-in. A deploy that arrives while Docker is not running stops at the backup step (nothing is changed); start Docker Desktop and run **Deploy production** again.
- **Before the service is installed** the runner starts at Windows sign-in through a per-user startup entry (HKCU Run, "HRFlowGitHubRunner"), so the PC must be signed in. If it is offline, a queued deploy waits (GitHub gives up after about 24 hours); start `D:/services/actions-runner/run.cmd`, and if the job still does not start, run **Deploy production** again with the same tag.
- **Check it:** GitHub > Settings > Actions > Runners should show `hrflow-prod-pc` as Idle.
- **PowerShell policy:** the deploy workflow starts its script with `-ExecutionPolicy Bypass` for that one process, so it works even when Windows blocks scripts by default.
