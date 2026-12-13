"""Pinned commercial terms, one authorization per order, and explicit recovery."""
import base64
import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ORIGIN = "https://csv-quality-x402.x402-microservices.workers.dev"
NETWORK = "eip155:8453"
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
RECIPIENT = "0x81c8853e1fef160b723d3b0ffbc567bc09f012c6"
PRICES = {"csv-quality": 50000, "domain-intelligence": 30000, "json-quality": 10000}
STATEMENT = "Authorize this specific x402 order operation"
ADDRESS = r"0x[0-9a-f]{40}"
SIGNATURE = r"0x[0-9a-f]{130}"


class ClientError(Exception):
    pass


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ClientError("Duplicate JSON member")
    return result


def read_json(raw):
    def invalid(_):
        raise ClientError("Nonstandard JSON number")
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid)


def compact(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=True,
                      allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return base64.b64encode(compact(value)).decode()


def decode(value):
    if not value or len(value) > 8192:
        raise ClientError("Missing or oversized protocol header")
    try:
        result = read_json(base64.b64decode(value, validate=True))
    except (ValueError, RecursionError):
        raise ClientError("Malformed protocol header") from None
    if not isinstance(result, dict):
        raise ClientError("Malformed protocol header")
    return result


def uri(plan):
    service = plan["service"]
    if service not in PRICES:
        raise ClientError("Unknown service")
    return ORIGIN + "/v1/" + service


def plan_order(service, body, budget, mode="key"):
    if service not in PRICES or mode not in {"key", "siwx"}:
        raise ClientError("Unknown service or recovery mode")
    if type(budget) is not int or budget < PRICES[service]:
        raise ClientError("Price exceeds customer budget in USDC base units")
    if not isinstance(body, dict) or len(compact(body)) > 65536:
        raise ClientError("Request must be a JSON object fitting in 64 KiB")
    return dict(service=service, body=body, budget=budget, mode=mode,
                key=secrets.token_hex(32) if mode == "key" else None,
                payment_id=secrets.token_hex(16) if mode == "siwx" else None)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass
class Reply:
    status: int
    headers: dict
    body: dict

    def header(self, name):
        return self.headers.get(name.lower())


def transport(method, url, headers, body=None):
    if not url.startswith(ORIGIN + "/v1/"):
        raise ClientError("Unexpected destination")
    request = Request(url, method=method, data=compact(body) if body is not None else None,
                      headers={"User-Agent": "x402-data-quality-agent-kit/0.3.0",
                               "Content-Type": "application/json", **headers})
    try:
        response = build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=22)
    except HTTPError as error:
        response = error
    except (TimeoutError, URLError, OSError):
        raise ClientError("Network outcome unknown. Recover this order before retrying.") from None
    with response:
        payload = response.read(262145)
        if len(payload) > 262144:
            raise ClientError("Response exceeds the local safety limit")
        try:
            body = read_json(payload) if payload else {}
        except (ValueError, RecursionError, ClientError):
            body = {}
        return Reply(response.status, {k.lower(): v for k, v in response.headers.items()}, body)


def verify_quote(plan, reply):
    if reply.status != 402:
        raise ClientError(f"Quote unavailable (HTTP {reply.status})")
    value = decode(reply.header("PAYMENT-REQUIRED"))
    try:
        terms, = value["accepts"]
        amount = PRICES[plan["service"]]
        extra = terms["extra"]
        valid = (value["x402Version"] == 2 and value["resource"]["url"] == uri(plan)
                 and terms["scheme"] == "exact" and terms["network"] == NETWORK
                 and terms["asset"].lower() == USDC and terms["payTo"].lower() == RECIPIENT
                 and terms["amount"] == str(amount) and amount <= plan["budget"]
                 and terms["maxTimeoutSeconds"] == 600 and extra["name"] == "USD Coin"
                 and extra["version"] == "2" and extra["assetTransferMethod"] == "eip3009"
                 and "orderNonce" not in extra)
        if not valid:
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ClientError("Quote differs from the pinned merchant terms or customer budget") from None
    return value


def credentials(plan):
    return {"Idempotency-Key": plan["key"]} if plan["mode"] == "key" else {}


def get_quote(plan, send=transport):
    return verify_quote(plan, send("GET", uri(plan), {}))


def units(atoms):
    whole, fraction = divmod(atoms, 1_000_000)
    return f"{whole}." + f"{fraction:06d}".rstrip("0").ljust(2, "0")


def approval_details(plan, quote):
    accepted, = quote["accepts"]
    return dict(service=plan["service"], url=uri(plan), body_sha256=digest(compact(plan["body"])),
                amount_usdc=units(int(accepted["amount"])), budget_usdc=units(plan["budget"]),
                amount_atoms=int(accepted["amount"]), budget_atoms=plan["budget"], network=NETWORK,
                asset=USDC, recipient=RECIPIENT)


def prepare_payment(plan, wallet, approve, save, send=transport, now=None):
    if "payment" in plan:
        raise ClientError("This order already has an authorization. Use recovery or exact retry.")
    quote = get_quote(plan, send)
    if approve(approval_details(plan, quote)) is not True:
        raise ClientError("Customer did not approve the payment")
    if not re.fullmatch(ADDRESS, wallet.address.lower()) or wallet.address.lower() == RECIPIENT:
        raise ClientError("Invalid customer wallet address")
    now = int(time.time()) if now is None else now
    accepted, = quote["accepts"]
    auth = {"from": wallet.address.lower(), "to": RECIPIENT, "value": accepted["amount"],
            "validAfter": str(now-10), "validBefore": str(now+540), "nonce": "0x"+secrets.token_hex(32)}
    signature = wallet.transfer_signature(dict(auth))
    if not isinstance(signature, str) or not re.fullmatch(SIGNATURE, signature.lower()):
        raise ClientError("Wallet did not provide an EIP-3009 signature")
    payment = {"x402Version":2, "resource":quote["resource"], "accepted":accepted,
               "payload":{"authorization":auth,"signature":signature.lower()}}
    extensions = quote.get("extensions", {})
    if isinstance(extensions.get("bazaar"), dict):
        payment["extensions"] = {"bazaar": extensions["bazaar"]}
    if plan["mode"] == "siwx":
        if "payment-identifier" not in extensions:
            raise ClientError("Service does not advertise Payment Identifier")
        payment.setdefault("extensions", {})["payment-identifier"] = {"info":{"id":plan["payment_id"]}}
        plan["order_id"] = digest(compact(["x402-order-v1", NETWORK, USDC, auth["from"], auth["nonce"]]))[:32]
    if len(encode(payment)) > 8192:
        raise ClientError("Payment payload exceeds the protocol header limit")
    plan["payment"] = payment
    save(plan)


def proof(extension, target, binding, wallet, now=None):
    now = time.time() if now is None else now
    host = ORIGIN.split("/")[2]
    try:
        info = extension["info"]
        issued, expires = (datetime.strptime(info[key], "%Y-%m-%dT%H:%M:%SZ")
                           for key in ("issuedAt", "expirationTime"))
        issued, expires = ((stamp-datetime(1970,1,1)).total_seconds() for stamp in (issued,expires))
        valid = (extension["supportedChains"] == [{"chainId":NETWORK,"type":"eip191"}]
                 and info["uri"] == target and info["domain"] == host and info["statement"] == STATEMENT
                 and info["version"] == "1" and info["resources"] == [binding]
                 and re.fullmatch(r"[a-f0-9]{32}", info["nonce"])
                 and expires-issued == 120 and issued-10 <= now < expires)
        if not valid:
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ClientError("SIWX challenge scope, commitment, or lifetime is invalid") from None
    addr = wallet.address
    message = (f"{host} wants you to sign in with your Ethereum account:\n{addr}\n\n"
               f"{STATEMENT}\n\nURI: {target}\nVersion: 1\nChain ID: 8453\nNonce: {info['nonce']}"
               f"\nIssued At: {info['issuedAt']}\nExpiration Time: {info['expirationTime']}"
               f"\nResources:\n- {binding}")
    signature = wallet.identity_signature(message)
    if not isinstance(signature, str) or not re.fullmatch(SIGNATURE, signature.lower()):
        raise ClientError("Wallet did not provide an EIP-191 signature")
    return encode({**info,"chainId":NETWORK,"type":"eip191","address":addr,"signature":signature})


def payment_result(plan, reply):
    if not isinstance(reply.body, dict):
        raise ClientError("Invalid result format")
    retry = reply.header("Retry-After")
    if reply.status != 200:
        return {"status":reply.status,"retry_after":retry}
    receipt = decode(reply.header("PAYMENT-RESPONSE"))
    identifier = reply.body.get("order_id")
    expected = plan["payment"]["payload"]["authorization"]["from"]
    if (receipt.get("success") is not True or receipt.get("network") != NETWORK
            or str(receipt.get("payer")).lower() != expected
            or not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(receipt.get("transaction")))
            or not re.fullmatch(r"[a-f0-9]{32}", str(identifier))
            or ("order_id" in plan and identifier != plan["order_id"])
            or not isinstance(reply.body.get("result"), dict)):
        raise ClientError("Result or payment receipt does not match this order")
    return {"status":200,"order_id":identifier,"result":reply.body["result"],"receipt":receipt,
            "confirmation":reply.body.get("confirmation", "merchant_reported_finalized")}


def submit(plan, wallet=None, send=transport, now=None):
    payment = plan["payment"]
    auth = payment["payload"]["authorization"]
    now = time.time() if now is None else now
    if now >= int(auth["validBefore"]):
        raise ClientError("Authorization expired. Use recovery. No replacement was signed.")
    target = uri(plan)
    signed = {**credentials(plan), "PAYMENT-SIGNATURE":encode(payment)}
    if plan["mode"] == "siwx":
        if wallet is None or wallet.address.lower() != auth["from"]:
            raise ClientError("The original customer wallet is required for SIWX")
        reply = send("POST", target+"/siwx/checkout", signed, plan["body"])
        if reply.status != 200:
            return {"status":reply.status,"retry_after":reply.header("Retry-After")}
        if reply.body.get("order_id") != plan["order_id"]:
            raise ClientError("Checkout returned a different order")
        fingerprint = digest(json.dumps({"authorization":auth,"signature":payment["payload"]["signature"]},
                                        sort_keys=True).encode())
        binding = "urn:x402:checkout:"+digest(compact(
            ["POST",target,digest(compact(plan["body"])),NETWORK,USDC,int(auth["value"]),
             RECIPIENT,auth["from"],auth["nonce"],fingerprint,plan["payment_id"]]))
        signed["SIGN-IN-WITH-X"] = proof(reply.body.get("extensions", {}).get("sign-in-with-x"),
                                        target, binding, wallet, now)
    return payment_result(plan, send("POST", target, signed, plan["body"]))


def recover(plan, wallet=None, send=transport, now=None):
    if "payment" not in plan:
        raise ClientError("No payment has been authorized for this order")
    target = uri(plan)
    if plan["mode"] == "key":
        return payment_result(plan, send("GET", target, credentials(plan)))
    if wallet is None or wallet.address.lower() != plan["payment"]["payload"]["authorization"]["from"]:
        raise ClientError("The original customer wallet is required for SIWX")
    order_id = plan["order_id"]
    target += "/siwx/result/"+order_id
    challenge = send("GET", target, {})
    if challenge.status != 402:
        return {"status":challenge.status,"retry_after":challenge.header("Retry-After")}
    data = decode(challenge.header("PAYMENT-REQUIRED"))
    if data.get("x402Version") != 2 or data.get("accepts") != [] or data.get("resource", {}).get("url") != target:
        raise ClientError("Recovery must be an auth-only challenge for this order")
    signed = proof(data.get("extensions",{}).get("sign-in-with-x"), target,
                   "urn:x402:result:"+order_id, wallet, now)
    return payment_result(plan, send("GET",target,{"SIGN-IN-WITH-X":signed}))
