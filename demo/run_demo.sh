#!/usr/bin/env bash
# MarketScout terminal demo (offline fixtures — no API key needed).
# For a live run: export CMC_API_KEY=... and drop --offline.
set -e
cd "$(dirname "$0")/.."
echo "== MarketScout agent, one cycle (offline fixture data) =="
python3 run_agent.py --offline --out out
echo
echo "== Alerts emitted =="
cat out/alerts-*.json | head -40
echo
echo "== MCP server: tools/list + one tools/call over stdio =="
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"market_overview","arguments":{}}}' \
  | CMC_OFFLINE=1 python3 run_mcp.py
