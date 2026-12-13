# x402 Data Quality Agent Kit

<!-- mcp-name: io.github.pavel-holub/x402-data-quality-agent-kit -->

Plan and buy small data quality reports with native USDC on Base. The agent integration covers CSV imports, structured JSON output, and email-domain DNS checks. The local MCP server explains the operations and has no payment tools. The customer uses the CLI to approve a specific order and sign it themselves.

| Service | Price | JSON input | Report |
| --- | ---: | --- | --- |
| CSV Quality | 0.05 USDC | `csv_base64`, optional required columns, type rules and a unique key | Missing headers, type failures, duplicates and issue positions |
| JSON Data Quality | 0.01 USDC | `document_base64` and `schema` | Syntax, duplicate keys and a bounded Draft 2020-12 schema |
| Domain Intelligence | 0.03 USDC | `domain` | Public A/AAAA/MX plus direct SPF and DMARC policy |

## Catch a silent data loss before import

A tool emits `{"count":3,"count":4}`. A usual Python JSON parse keeps only 4. Checking the resulting object against an integer schema can now pass. Send the original bytes instead. The hosted report for this fixture includes `{"status":"fail","errors":[{"code":"duplicate_key","path":[{"member":1}]}]}` (excerpt). Hold the import, ask the source to resolve the conflict, then validate the corrected input.

**Try it offline.** From this repository run `python3 examples/workflows.py`. [Full inputs and validator outputs](https://github.com/pavel-holub/x402-data-quality-agent-kit/blob/v0.3.0/examples/workflows.json) are synthetic, captured locally, with no paid orders.

| Trigger | Decision in the example | When free local tools are better |
|---|---|---|
| Agent hands raw JSON to another tool | Block duplicate count, allow the corrected document | Python object_pairs_hook plus jsonschema in a trusted runtime |
| CSV batch arrives | Hold a row with an invalid amount and repeated ID, flag an empty amount, allow the corrected batch | csv, SQL constraints or a local import pipeline for private or high-volume files |
| Public email DNS changes | Compare MX, SPF and direct DMARC before and after the expected DNS propagation delay. Check that the intended quarantine policy appears. | dig or a local resolver where available. This is a mocked record change, not a deliverability audit. |

Consider a hosted report when your agent can call HTTPS but cannot install validation dependencies or use DNS, and the input is safe to share. Use the same rule version across tools. For each distinct corrected input or DNS snapshot, a hosted check is a separate purchase requiring approval. Do not buy the fixtures.

## One guided purchase (customer terminal only)

Install with `python3 -m pip install 'x402-data-quality-agent-kit[wallet]==0.3.0'` in a dedicated Python 3.10+ environment. Choose **one** intended order with your own input and a new private directory. CSV and DNS use the JSON envelopes shown in examples. For JSON, keep your original document and provide the schema separately.

```sh
x402-data-quality buy json-quality raw.json ./order-1 --schema schema.json --budget-usdc 0.01 --keystore ./customer-keystore.json
x402-data-quality buy csv-quality csv-request.json ./order-2 --budget-usdc 0.05 --keystore ./customer-keystore.json
x402-data-quality buy domain-intelligence domain-request.json ./order-3 --budget-usdc 0.03 --keystore ./customer-keystore.json
```

The CLI creates the private plan, checks a quote, shows the price and budget in USDC and atomic units, and asks you to type PAY before signing. It saves the authorization before submission. A success returns a JSON object with receipt and result. Only consume validated output after exit 0 and HTTP status 200. A fail report is a completed billable check. Keep receipts, inputs and recovery files private.

After submission the CLI schedules up to five recovery rounds within 60 seconds. In-flight requests can take longer. Exit 2 means no usable result yet. Check the safe advice and wait for Retry-After. Exit 1 means an error or interruption. Follow the printed continuation command. For an uncertain payment use `x402-data-quality resume ./order-1` (add the original `--keystore` for SIWX). Resume only retrieves, never creates a payment signature. SIWX may need a fresh identity proof. Never start a second order to fix an ambiguous first one. If you declined before signing, stop or review your existing plan later.

[Offline AgentCash compatibility lab](https://github.com/pavel-holub/x402-data-quality-agent-kit/blob/v0.3.0/examples/AGENTCASH.md) includes process restart recovery. Live AgentCash checkout is not enabled.

Start with the included synthetic examples or [see the three workflows](https://csv-quality-x402.x402-microservices.workers.dev/docs/workflows.md). Check [OpenAPI](https://csv-quality-x402.x402-microservices.workers.dev/openapi.json) for exact schema and [the payment and recovery guide](https://csv-quality-x402.x402-microservices.workers.dev/docs/api.md) for wire details.

## Service and data limits

Payments use native USDC on Base Mainnet, chain ID 8453 and token contract `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`. The client checks the merchant, service URL, chain, token, exact price and customer budget before requesting approval.

| Input | Limits and coverage |
| --- | --- |
| CSV | UTF-8 encoded as Base64, up to 32 KiB decoded, 2,000 data rows and 40 columns. Use comma or semicolon. Column types are text, integer, decimal, and ISO calendar date. |
| JSON | UTF-8 encoded as Base64, up to 32 KiB, 24 container levels and 2,048 nodes. Schema limit is 8 KiB, 12 levels and 96 schema nodes. Reports include up to 20 errors. |
| Domain | One public ASCII DNS name with up to 253 characters after removing a final dot. Checks A, AAAA, MX and directly published SPF and DMARC. It does not evaluate SPF includes, inherit DMARC, or send mail. |

The JSON service accepts a bounded Draft 2020-12 profile with boolean schemas, a matching root `$schema`, `type`, `properties`, `required`, `items`, boolean `additionalProperties`, length/item/property bounds and integer numeric bounds. References, regular expressions, format validation and schema combinators are outside this profile. Requests use a JSON envelope of at most 64 KiB.

### Charges and current pilot

A completed quality report is billable whether it shows pass or fail. Invalid JSON syntax inside a valid JSON service envelope can produce a completed, billable validation report. Invalid envelopes, invalid CSV syntax, invalid or unsupported schemas, oversized inputs and processing failures that occur before a report is ready are rejected before settlement. Documentation, static examples, price checks and result recovery are free. If a timeout occurs after submission, an order may still settle. Recover the existing result before trying to purchase again.

The merchant binds an accepted authorization to its input and service and reserves it atomically before settlement. The client saves one authorization per order and uses the same order for retries. Each payment needs explicit customer approval. A stock x402 client must retain the private Idempotency-Key or complete the optional Payment Identifier plus SIWX exchange. SIWX recovery uses the original Base EOA. Receipts may be issued before full Base finality. The pilot has shared settlement and queue limits, and can return HTTP 429 or 503. Honor `Retry-After`. The documented pilot is experimental.

### Data processing and retention

Planning and MCP examples run locally. A price check sends no input. For a purchase, the HTTPS gateway and merchant process the request body in transit and do not write raw CSV or JSON documents to the order database. For Domain, a public recursive DNS provider receives the queried name. Completed reports are held for recovery and can contain a domain and public records or caller-supplied CSV rule names, alongside hashes and validation results. A confirmed result is retrievable for 24 hours. Old confirmed report bodies are cleared on later order activity; pending reports may remain while settlement is unresolved. The service keeps payment and deduplication records, including on-chain transaction data, public payer addresses, request hashes and order status, independently of result expiry. The gateway may process request metadata to enforce quotas. Only aggregated counts are used for business reporting.

The local order directory holds your request, recovery credential and signed authorization. Keep it private and retain it until your result is recovered. Share only information you are authorized to send; for sensitive documents, use local validation.

## Start with an unparsed JSON file

Use a dedicated Python 3.10+ environment on macOS or Linux. Planning and this synthetic example stay offline. No Node.js, wallet or payment is needed.

```sh
python3 -m pip install 'x402-data-quality-agent-kit==0.3.0'
demo=$(mktemp -d)
printf '%s' '{"count":3,"count":4}' > "$demo/raw.json"
printf '%s' '{"type":"object","required":["count"]}' > "$demo/schema.json"
x402-data-quality plan json-quality "$demo/raw.json" "$demo/order" --schema "$demo/schema.json" --budget-usdc 0.01
```

With `--schema`, pass the original UTF-8 file before parsing it. The CLI encodes every byte locally, including duplicate keys. Planning prepares an order only. The hosted report would flag the duplicate. Do not buy the demo. Without this flag the existing Base64 envelope is required. The server checks the supported schema profile. For any service choose exactly one of `--budget-usdc` (decimal point, up to six fractional digits, no rounding) or `--budget-atoms`. MCP payment_plan also accepts a decimal string budget_usdc instead of budget_atoms.

For an intentional purchase install `python3 -m pip install 'x402-data-quality-agent-kit[wallet]==0.3.0'`. Always use a new private directory for a new order and preserve it across retries. A standard x402 signer without a private recovery key or the complete Payment Identifier + SIWX checkout can receive HTTP 428. A payment ID alone does not grant access. Never put recovery keys in model prompts or logs. Never create a new authorization for an uncertain payment.

## Install locally

Use Python 3.10 or later on macOS or Linux. In the unpacked release folder:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install '.[wallet]'
x402-data-quality --help
```

The optional `wallet` dependency is needed for paying with a customer-owned encrypted Web3 Secret Storage v3 keystore. Keep the keystore and passphrase local. The buyer signs an EIP-3009 authorization only after confirming the exact offer and budget in the customer's terminal. Never send a secret, unlock a wallet, or approve a payment through an agent. The customer should run payment commands themselves. The software supplies an interactive prompt; the safety boundary also depends on the customer controlling their terminal and wallet. Hardware and smart-contract wallets are outside this CLI's tested scope. Other local clients can implement the two signing methods using their own signer and approval UI.

## Try a synthetic workflow without paying

```sh
x402-data-quality plan json-quality ./examples/json-quality.json "$HOME/.local/state/json-example" --budget-atoms 10000
```

Planning stays local. `--budget-atoms` is the maximum for exactly one order in millionths of USDC. The three service prices are 50000, 10000, and 30000 units. A budget lower than the price stops before any remote call. A larger budget never raises the accepted price.

For your own intended purchase, replace the example with your authorized input and use a separate order directory. The customer should review the data before allowing any network call. For a live unsigned check use `x402-data-quality quote ORDER_DIR`. The quote sends no document or recovery credential. Submit only inputs authorized for sharing. For an intended purchase only, the customer runs `x402-data-quality pay ORDER_DIR --keystore /path/to/customer-keystore.json`. The client checks the pinned URL, network, token, amount and recipient before asking for approval. It prints the request hash and maximum budget. It persists one signed authorization before publishing it.

## Recover after a timeout

Use `x402-data-quality recover ORDER_DIR` with the original order directory. It only retrieves an existing result. Add `--keystore` for orders created with `plan … --mode siwx`; SIWX requires a fresh proof from the original EOA. Default recovery uses a private Idempotency-Key. Keep the order directory private because it holds the input and recovery material. Its files are mode 0600 under a directory that must be mode 0700. Do not copy it into a Git checkout or agent context.

Follow `retry_after` on HTTP 202 or 429 and use the scheduled wait even when payment status is ambiguous. If recovery cannot find the order, `resend ORDER_DIR` can only reuse the original still-valid signed authorization, after a separate terminal confirmation. The client never signs a replacement automatically. A repeated order may return the same result and receipt. The client checks the merchant receipt shape, network, and payer. Check the transaction independently if you need chain finality. A merchant may return a successful result before full finality. The server normally retains confirmed results for 24 hours.

## Connect a local MCP client

Use the full path to the executable from the environment, for example:

```json
{
  "mcpServers": {
    "x402-data-quality": {
      "command": "/absolute/path/to/.venv/bin/x402-data-quality-mcp",
      "args": []
    }
  }
}
```

Tools are `list_services`, `synthetic_example`, and `payment_plan`. They operate offline and receive no credentials or private input files. The Agent Skill can be installed from GitHub with `npx skills add pavel-holub/x402-data-quality-agent-kit --skill x402-data-quality`. To activate the skill without network access, use the unpacked `skills` directory. The included MCP Registry manifest describes the local stdio server.
