---
name: x402-data-quality
description: Plan CSV import checks, JSON output validation and public email DNS audits. Use synthetic examples offline, compare local alternatives, and get affirmative customer approval before any Base USDC payment.
---

# CSV, JSON and email DNS checks

Example: raw `{"count":3,"count":4}` should produce fail with duplicate_key. Hold the handoff. Never infer the correct count. Recheck a corrected input only as a distinct customer-approved order. Replay the synthetic cases with `python3 examples/workflows.py` from the client repository. No purchase is needed.

For a real checkout give the customer this terminal command with their own paths: `x402-data-quality buy json-quality RAW PRIVATE_ORDER_DIR --schema SCHEMA --budget-usdc 0.01 --keystore KEYSTORE`. They must run it themselves. On timeout or exit 2, respect Retry-After and give them `x402-data-quality resume PRIVATE_ORDER_DIR` with the original keystore for SIWX. Resume cannot make a new payment. Stop on unclear state and never request secrets. Consume a report only on exit 0 and status 200. A fail is billable and blocks the handoff. Prefer local parsing with duplicate detection for sensitive data.

For client 0.3.0, use the unparsed UTF-8 document with `x402-data-quality plan json-quality INPUT ORDER_DIR --schema SCHEMA --budget-usdc 0.01` only after agreeing on the customer budget. Preserve duplicate keys. Never parse and reserialize the original. Older envelopes and --budget-atoms still work. MCP payment_plan accepts budget_usdc as a decimal string. Keep the original order directory private. A bare x402 payment may receive 428. Never authorize again on an unknown result.

- CSV Quality checks UTF-8 data before database import. It checks required columns, type rules and duplicate keys for 0.05 USDC.
- JSON Data Quality diagnoses invalid JSON, duplicate keys and a bounded JSON Schema Draft 2020-12 profile for 0.01 USDC per completed report.
- Domain Intelligence describes public A, AAAA, MX and direct SPF and DMARC records for 0.03 USDC. It does not certify deliverability or follow SPF includes.

Use local tools first if they fit. Obtain permission before sending customer data to a remote service. Use the static synthetic examples for integration development. Never ask for a seed phrase, private key, wallet password or recovery key.

For a real purchase, confirm which service and inputs the customer intends to send and the maximum approved amount. Read the [public API contract](https://csv-quality-x402.x402-microservices.workers.dev/openapi.json) and use the customer-local CLI from this skill's distribution repository. Give the customer the exact command to run themselves in a trusted terminal. Do not select or unlock a wallet, confirm a payment, or operate the customer's terminal. MCP tools from this distribution provide plans and examples only.

For a pending request, retain the original private order directory and follow Retry-After. Run recovery using the original Idempotency-Key or have the original wallet answer the separately scoped SIWX proof. Do not create a replacement purchase on an HTTP error, lost response or timeout. See the [API and recovery guide](https://csv-quality-x402.x402-microservices.workers.dev/docs/api.md).
