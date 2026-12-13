# AgentCash recovery example · offline only

Use a disposable checkout, Node 22+ and no real wallet. Install the pinned dependency in a scratch directory outside your repository. Run from the repository root.

```sh
lab=$(mktemp -d)
npm install --prefix "$lab" --ignore-scripts --no-audit --no-fund agentcash@0.17.1
export NODE_PATH="$lab/node_modules"
node examples/agentcash.mjs timeout "$lab/order"
node examples/agentcash.mjs resume "$lab/order"
```

Try 200, 202 or 504 instead of timeout with a separate new directory for each scenario. Expect HOLD on the recovered duplicate-key report. The output is JSON for the next tool. Respect a real server's Retry-After before manual recovery.

AgentCash parses the request, handles the x402 challenge, applies the amount ceiling and asks a simulated signer to authorize. The example uses internal modules specific to 0.17.1. It keeps a random 32-byte Idempotency-Key outside arguments and logs, persists state before the attempt, checks the exact typed transfer, and performs recovery by an unsigned GET with that same key outside the paying client. The synthetic merchant state shares the fixture file. A missing result stops the workflow. No automatic replay, real signatures or network requests.

**Live boundary.** The CLI accepts custom headers and maxAmount, but passing the key as a CLI argument would expose it. The CLI's automatic signing path does not expose a documented per-order callback to verify the actual typed recipient, asset, chain and amount before signature and collect consent. A separate quote cannot pin a later challenge. A paying fetch is also unsuitable for read-only recovery if the server responds 402 again. We need an official wallet interface with a pre-sign policy hook and private header handling. This example does not open the AgentCash wallet or export its key. Never replace the mock with raw customer credentials.
