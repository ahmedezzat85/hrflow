# Settings registry

One file, `config/settings.toml`, lists every setting (environment variable) of HRFlow and Support: what it is for, who
uses it, which environments need it, and whether it is secret. It holds **names and meaning, never a secret value**.

| What | Where | In Git |
|---|---|---|
| Names, meaning, safe defaults | `config/settings.toml` | Yes |
| Templates `.env.example`, `.env.prod.example` | Generated from the registry | Yes |
| Values for your own PC | `.env` in the repo root | No |
| Values for the test stack | `deploy/test/.env`, made-up and random | No |
| Values for production | The host `.env` file (see `deploy/prod/RUNBOOK.md`) | No |

## Everyday use

`tools/envreg.py` needs Python 3.11 or newer and no packages. It never prints a value. On Windows, write `py` instead of
`python` when `python` is an older version.

    python tools/envreg.py list            every setting
    python tools/envreg.py init local      make your .env, or add settings that are new since you made it
    python tools/envreg.py check local     name what is missing, unknown or of the wrong kind
    python tools/envreg.py verify          what GitHub checks on every pull request

`init` never changes a value that is already in the file. To compare two environments without showing any value, add
`--different-from <other file>` to `check`: it fails when both use the same secret.

## Adding a setting

1. Register it. Add `--secret` for a password or key, and `--generate random` when the tool should make the value.

       python tools/envreg.py add MAIL_SENDER --about "Address that HRFlow sends mail from" --group app --used-by hrflow

2. Read it in the code, and pass it in `deploy/prod/docker-compose.yml` (and `deploy/test/compose.yml` if tests need it).
3. Run `init` for each environment. Its file gets the new line.

`verify` fails when code or a compose file uses a setting that is not registered, when a registered one is no longer used,
and when a template was edited by hand.

## Using it in another project

Copy `tools/envreg.py` and write a new `config/settings.toml`. The tool knows nothing about HRFlow, Docker or any cloud:
its input is the registry and its output is plain `.env` files, which every platform can read.

The MCP server (`mcp_server/`) is configured on its own and is not in this registry.
