"""Link between HRFlow and the Support service (MSG-1d). Owned by Core.

Off by default (PLATFORM_LINK_ENABLED=false): HRFlow then works exactly as before. The three tables exist either way,
empty. When on, HRFlow trusts the listed service keys on /internal/v1 and can send messages through its outbox,
delivered by `python -m platform_link.worker`. It also publishes the public keys of person tokens (SIGN-2b) at
GET /internal/v1/sign-in/keys, and refuses to start without a person signing key. The platform_kit library is imported only when the link is used.
"""
