"""Messages the contracts module receives from HRFlow. Loaded by app.registry.load_message_handlers."""
from app.contracts import billing_state
from app.service.inbox import register


@register("billing.state", 1)
def apply_billing_state(session, envelope) -> None:
    billing_state.apply(session, envelope)
