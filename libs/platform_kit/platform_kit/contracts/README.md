# Message contracts

One JSON Schema per message type and version: `<type>.v<schema_version>.json`, plus `envelope.v1.json` for the
fields every message carries. Both services validate against these files, so a change here runs the contract tests
in both pipelines.

Rules:
- A new field that the receiver may ignore is a compatible change in the same version.
- Removing or renaming a field, or changing its meaning, needs a new version; the producer sends the old version
  until every receiver understands the new one.
- Payloads carry ids, names and states, never ticket text, connection details, salaries or bank data.
