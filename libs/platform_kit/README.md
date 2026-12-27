# platform_kit

Small shared library for HRFlow (`be/`) and the Support service (`support/be/`).
It holds plumbing only: database engine set-up, logging, service identities, person tokens (`person_auth`), the outbox, file storage.
It never holds business rules or table definitions; each service defines its own tables.

Install for development: `pip install -e libs/platform_kit`.
