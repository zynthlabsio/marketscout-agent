"""MarketScout MCP server.

Exposes live CoinMarketCap market data to any MCP-compatible LLM client
(Claude, Cursor, custom agents) as five tools, over stdio JSON-RPC:

* ``market_overview``  — global metrics + regime classification
* ``top_movers``       — liquid gainers/losers from the listings endpoint
* ``asset_snapshot``   — quote + metadata + risk flags for one symbol
* ``screen_assets``    — explainable filter over the top listings
* ``budget_status``    — the API key's plan + remaining credits (free call)

Implemented with the Python standard library only (plus ``requests`` via the
client module) so it runs anywhere Python 3.11+ does:

    CMC_API_KEY=... python3 run_mcp.py

Set ``CMC_OFFLINE=1`` to serve the bundled fixtures instead (demo/testing).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import signals
from .client import CMCClient, CMCError, fixture_transport

PROTOCOL_VERSION = "2024-11-05"
_listings_cache: list[dict] = []


def get_client() -> CMCClient:
    if os.environ.get("CMC_OFFLINE") == "1":
        demo_dir = Path(__file__).resolve().parent.parent / "demo"
        fixtures = {}
        mapping = {
            "/v1/cryptocurrency/listings/latest": "fixture_listings.json",
            "/v1/global-metrics/quotes/latest": "fixture_global_metrics.json",
            "/v1/cryptocurrency/quotes/latest": "fixture_quotes.json",
            "/v2/cryptocurrency/info": "fixture_info.json",
            "/v1/key/info": "fixture_key_info.json",
        }
        for path, filename in mapping.items():
            fixtures[path] = json.loads((demo_dir / filename).read_text())
        return CMCClient(transport=fixture_transport(fixtures))
    return CMCClient()


def get_listings(client: CMCClient) -> list[dict]:
    global _listings_cache
    if not _listings_cache:
        _listings_cache = client.listings_latest(limit=200)
    return _listings_cache


TOOLS = [
    {
        "name": "market_overview",
        "description": "Total market cap, 24h volume, BTC/ETH dominance and a "
                       "risk-on / risk-off / sideways regime call, from the "
                       "CoinMarketCap global-metrics endpoint.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "top_movers",
        "description": "Top liquid gainers or losers over 24h (stablecoins and "
                       "sub-$1M-volume assets excluded).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": ["gainers", "losers"],
                              "default": "gainers"},
                "limit": {"type": "integer", "default": 5},
                "min_volume_usd": {"type": "number", "default": 1000000},
            },
        },
    },
    {
        "name": "asset_snapshot",
        "description": "Price, 24h/7d change, volume, market cap, tags and "
                       "risk flags for one asset symbol (e.g. BTC).",
        "inputSchema": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "required": ["symbol"],
        },
    },
    {
        "name": "screen_assets",
        "description": "Screen the top-200 listings by 24h % change, volume "
                       "and market-cap floors. Returns matching assets with "
                       "risk flags.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "min_percent_change_24h": {"type": "number"},
                "max_percent_change_24h": {"type": "number"},
                "min_volume_usd": {"type": "number", "default": 1000000},
                "min_market_cap_usd": {"type": "number", "default": 0},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "budget_status",
        "description": "The CMC API key's plan and remaining credit budget "
                       "(/v1/key/info — a free call), so an agent can pace "
                       "its own polling.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call_tool(name: str, args: dict, client: CMCClient) -> str:
    if name == "budget_status":
        return json.dumps(client.key_info(), indent=2)
    if name == "market_overview":
        return json.dumps(signals.market_regime(client.global_metrics()),
                          indent=2)
    if name == "top_movers":
        rows = signals.top_movers(
            get_listings(client),
            n=int(args.get("limit", 5)),
            direction=args.get("direction", "gainers"),
            min_volume_usd=float(args.get("min_volume_usd", 1_000_000)))
        return json.dumps(rows, indent=2)
    if name == "asset_snapshot":
        symbol = str(args["symbol"]).upper()
        quotes = client.quotes_latest([symbol])
        info = client.metadata([symbol])
        asset = quotes.get(symbol) or {}
        asset = asset[0] if isinstance(asset, list) else asset
        meta = info.get(symbol) or {}
        meta = meta[0] if isinstance(meta, list) else meta
        from .client import quote_of
        q = quote_of(asset)
        return json.dumps({
            "symbol": symbol,
            "name": asset.get("name"),
            "price": q.get("price"),
            "percent_change_24h": q.get("percent_change_24h"),
            "percent_change_7d": q.get("percent_change_7d"),
            "volume_24h": q.get("volume_24h"),
            "market_cap": q.get("market_cap"),
            "tags": meta.get("tags"),
            "description": (meta.get("description") or "")[:400],
            "risk_flags": signals.asset_risk_flags(asset),
        }, indent=2)
    if name == "screen_assets":
        rows = signals.screen_assets(
            get_listings(client),
            min_percent_change_24h=args.get("min_percent_change_24h"),
            max_percent_change_24h=args.get("max_percent_change_24h"),
            min_volume_usd=float(args.get("min_volume_usd", 1_000_000)),
            min_market_cap_usd=float(args.get("min_market_cap_usd", 0)),
            limit=int(args.get("limit", 20)))
        return json.dumps(rows, indent=2)
    raise CMCError(f"Unknown tool: {name}")


def handle_message(msg: dict, client: CMCClient) -> dict | None:
    """Handle one JSON-RPC message; returns a response dict or None."""
    method = msg.get("method")
    msg_id = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "marketscout", "version": "1.0.0"},
        }}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params", {})
        try:
            text = call_tool(params.get("name", ""),
                             params.get("arguments", {}) or {}, client)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": text}],
                "isError": False,
            }}
        except Exception as exc:  # surface as tool error, not protocol error
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"Error: {exc}"}],
                "isError": True,
            }}
    if msg_id is not None:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None


def main() -> int:
    client = get_client()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        response = handle_message(msg, client)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
