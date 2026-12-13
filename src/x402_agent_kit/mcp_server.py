"""Customer-local MCP server. Tools provide offline plans and examples."""
import json
from importlib.resources import files
from typing import Any, Literal

from .inputs import usdc_atoms
from .client import ClientError, NETWORK, ORIGIN, PRICES, units


Service = Literal["csv-quality", "domain-intelligence", "json-quality"]


def main():
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

    server = FastMCP("x402 Data Quality")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    def list_services() -> list[dict[str, Any]]:
        """Get fixed prices in native Base USDC base units and service documentation."""
        return [{"service":s,"amount_atoms":p,"amount_usdc":units(p),"network":NETWORK,"endpoint":ORIGIN+"/v1/"+s,
                 "documentation":ORIGIN+"/services/"+s} for s,p in PRICES.items()]

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    def synthetic_example(service: Service) -> dict[str, Any]:
        """Get a static synthetic payload and example result. This runs locally."""
        return json.loads(files("x402_agent_kit").joinpath("examples.json").read_text())[service]

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    def payment_plan(service: Service, budget_atoms: int | None = None, budget_usdc: str | None = None) -> dict[str, Any]:
        """Check a budget and get instructions for a customer-approved CLI purchase."""
        if (budget_atoms is None) == (budget_usdc is None):
            return {"within_budget": False, "error": "Choose exactly one budget unit"}
        if budget_usdc is not None:
            try:
                budget_atoms = usdc_atoms(budget_usdc)
            except ClientError as error:
                return {"within_budget": False, "error": str(error)}
        price = PRICES[service]
        return {"service":service,"price_atoms":price,"price_usdc":units(price),
                "budget_atoms":budget_atoms,"budget_usdc":units(budget_atoms) if type(budget_atoms) is int and budget_atoms>=0 else None,"network":NETWORK,
                "within_budget":type(budget_atoms) is int and budget_atoms >= price,
                "approval":"Customer runs x402-data-quality pay in their interactive terminal.",
                "recovery":"Customer runs x402-data-quality recover with the original order directory.",
                "docs":ORIGIN+"/docs/api.md"}

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
