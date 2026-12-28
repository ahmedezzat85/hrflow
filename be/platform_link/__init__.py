"""Link between HRFlow and the Support service (MSG-1d). Owned by Core.

Off by default (PLATFORM_LINK_ENABLED=false): HRFlow then works exactly as before. Its tables exist either way,
empty. When on, HRFlow trusts the listed service keys on /internal/v1 and can send messages through its outbox,
delivered by `python -m platform_link.worker`. It also publishes the public keys of person tokens (SIGN-2b) at
GET /internal/v1/sign-in/keys, and refuses to start without a person signing key. Sign-in codes (SIGN-2c,
sign_in.py) add GET /api/auth/app/authorize for the browser and POST /internal/v1/sign-in/token for the service.
record_changes.py (MSG-3b) raises the versions of products, staff and holidays, also while the link is off, and sends
their changes while it is on. The platform_kit library is imported only when the link is used.
"""
