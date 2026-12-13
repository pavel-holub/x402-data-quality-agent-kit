"""One customer-approved checkout, followed exclusively by bounded read-only recovery."""
import math
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPException

from .client import ClientError, PRICES, prepare_payment, recover, submit, transport, units

ADVICE = {
    202: "Pending. Keep this order and resume after the wait.",
    400: "Invalid request. Check the input format and service limits.",
    401: "Authentication failed. Check the original credentials.",
    402: "Payment not established. Inspect this order before any new purchase.",
    403: "Access denied. Check the original key or wallet.",
    404: "No result found. Verify order state before considering a manual resend.",
    413: "Request too large. Check service limits.",
    422: "Unsupported input or schema. Review validation limits.",
    428: "Missing order credentials. Restore the original order directory.",
    429: "Rate limited. Respect the cooldown before recovery.",
    502: "Gateway error. Recover only.",
    503: "Service unavailable. Recover only.",
    504: "Gateway timeout. Payment may have succeeded. Recover only.",
}


def amounts(order):
    price = PRICES[order["service"]]
    return dict(price_atoms=price, price_usdc=units(price),
                budget_atoms=order["budget"], budget_usdc=units(order["budget"]))


def delay(value):
    if value is None:
        return 3
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value)<=12:
        return max(1, int(value))
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo:
            return max(1, math.ceil(dt.timestamp()-time.time()))
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def checkout(order, wallet, approve, save, *, resume=False, send=transport, window=60):
    if not resume:
        if wallet is None:
            raise ClientError("An encrypted keystore is required")
        prepare_payment(order, wallet, approve, save, send)
    elif "payment" not in order:
        raise ClientError("No saved authorization. Review the existing plan before using pay.")
    if order.get("retry_blocked"):
        raise ClientError("Invalid Retry-After. Check with the operator before retrying.")
    deadline = time.monotonic()+window
    result = {"status":order.get("last_status",202)}
    for index in range(6):
        wait = max(0, order.get("retry_at",0)-time.time())
        if time.monotonic()+wait >= deadline:
            break
        if wait:
            time.sleep(wait)
        if time.monotonic() >= deadline or time.time()<order.get("retry_at",0):
            break
        try:
            if not resume and index == 0:
                result = submit(order, wallet, send)
            else:
                result = recover(order, wallet, send)
        except (OSError, HTTPException, ClientError) as exc:
            if isinstance(exc,ClientError) and not str(exc).startswith("Network outcome unknown"):
                raise
            result = {"status":None}
        status = result["status"]
        if status == 200:
            if "result" not in result or "receipt" not in result:
                raise ClientError("Missing authenticated result")
            return {**result, **amounts(order)}
        seconds = delay(result.get("retry_after"))
        order.update(last_status=status, retry_at=math.ceil(time.time()+(seconds or 0)),
                     retry_blocked=seconds is None)
        save(order)
        if seconds is None or status not in (None,202,429,502,503,504):
            break
    return {**amounts(order), "status":result["status"],
            "retry_after_seconds":max(0,math.ceil(order.get("retry_at",0)-time.time())) if not order.get("retry_blocked") else None,
            "advice":"Invalid Retry-After. Stop and review." if order.get("retry_blocked") else
            ADVICE.get(result["status"], "Outcome unknown. Keep the order and recover only.")}
