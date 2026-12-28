# HRFlow: Simple HR Management System

HR and finance system of one company (`be/`, `fe/`), with a separate Support service (`support/`). The rules for working
in this repository are in [AGENTS.md](AGENTS.md).

## Settings

[config/settings.toml](config/settings.toml) names every setting. Your own values stay in `.env`, which is never
committed. The tool needs Python 3.11 or newer; on Windows use `py`, elsewhere `python3`.

| Step | Command |
|---|---|
| Make your `.env`, or add settings that are new | `py tools/envreg.py init local` |
| Check your `.env` (never prints a value) | `py tools/envreg.py check local` |
| Register a new setting | `py tools/envreg.py add NAME --about "What it is for"` |
| Run the check that GitHub runs | `py tools/envreg.py verify` |

Never edit `.env.example` or `.env.prod.example` by hand: they are generated. Full guide:
[Settings registry](docs/project-context/settings-registry.md).

## Try a branch in a clean test copy (Windows)

Needs Git and Docker Desktop. It uses made-up people and an empty database, and never touches production.

| Step | Command |
|---|---|
| Start (asks for the branch; Enter = main) | `.\deploy\local\test-env.ps1` |
| Start one branch | `.\deploy\local\test-env.ps1 start -Branch feat/x` |
| Stop, see or delete it | `.\deploy\local\test-env.ps1 stop`, `status` or `remove` |

1. Open `https://hrflow.demo.localhost:28443` and accept the certificate warning, which is expected here.
2. Sign in as `test.admin@example.test`. There is no password.
3. For your own test settings, edit `D:\services\hrflow-verify\settings.env` (one `NAME=value` per line) and start again.

Full guide: [Test stack](deploy/test/README.md).

## More

- Set up the backend for development: [be/SETUP_GUIDE.md](be/SETUP_GUIDE.md)
- Run and back up production: [deploy/prod/RUNBOOK.md](deploy/prod/RUNBOOK.md)
- Path to the cloud, and what must be done first: [docs/platform/deployment-phases.md](docs/platform/deployment-phases.md)
