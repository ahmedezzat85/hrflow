# Message contracts

One JSON Schema per message type and version: `<type>.v<schema_version>.json`, plus `envelope.v1.json` for the
fields every message carries. Both services validate against these files, so a change here runs the contract tests
in both pipelines.

`examples/` holds one whole message, with made-up data, for each contract that has a producer and a receiver built
separately (from MSG-3a on). Both services test against it (`messages.example`).

Rules:
- A new field that the receiver may ignore is a compatible change in the same version.
- Removing or renaming a field, or changing its meaning, needs a new version; the producer sends the old version
  until every receiver understands the new one.
- Payloads carry ids, names and states, never ticket text, connection details, salaries or bank data.

`examples/billing.check.v1.json` is not a message: it is one page of Support's answer to HRFlow's daily billing check
(`GET /internal/v1/billing/requests`, BIL-6). Both services test against it.
