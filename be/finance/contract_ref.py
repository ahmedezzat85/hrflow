"""What Finance shows about the Contracts request behind an invoice or a waiting payer (BIL-2a)."""


def cancellation(row) -> dict | None:
    """The contract was cancelled in Contracts while its request was out (billing.cancelled)."""
    if row.cancelled_at is None:
        return None
    return {"by": row.cancelled_by_name or "", "at": row.cancelled_at.isoformat() + "Z", "reason": row.cancel_reason or ""}


def contract_ref(row) -> dict:
    request = row.request
    return {
        "request_id": row.id,
        "agreement_number": row.agreement_number,
        "client_name": request.get("client_name") or "",
        "asked_by": (request.get("asked_by") or {}).get("name") or "",
        "asked_at": request.get("asked_at"),
        "state": row.state,
        "cancelled": cancellation(row),
        # BIL-5: a voided invoice of this request can be made again. A linked imported invoice was not made by it.
        "reissuable": row.state == "drafted" and row.kind != "existing_invoice",
        "linked": row.kind == "existing_invoice",  # BIL-3d: once void, it can be unlinked
    }
