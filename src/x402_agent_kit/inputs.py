"""Exact customer budgets and byte-preserving local document preparation."""
import base64
import re

from .client import ClientError, read_json


def usdc_atoms(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?", value):
        raise ClientError("Use decimal USDC with a point and at most six fractional digits")
    whole, _, fraction = value.partition(".")
    return int(whole) * 1_000_000 + int(fraction.ljust(6, "0"))


def read_limited(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ClientError("Empty file or size limit exceeded")
    try:
        raw.decode("utf-8")
    except UnicodeError:
        raise ClientError("Expected UTF-8 input") from None
    return raw


def json_envelope(document, schema_path):
    raw = read_limited(document, 32768)
    try:
        schema = read_json(read_limited(schema_path, 8192))
    except (ValueError, RecursionError):
        raise ClientError("Invalid JSON schema file") from None
    if not isinstance(schema, (dict, bool)):
        raise ClientError("Expected an object or boolean schema")
    return {"document_base64": base64.b64encode(raw).decode("ascii"), "schema": schema}
