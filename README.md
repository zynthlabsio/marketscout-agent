# MarketScout — an autonomous market-intelligence agent on the CoinMarketCap API

**Track: AI Agents and Automation** · Build with CMC: API Hackathon Round 2 (CoinMarketCap × DoraHacks)

MarketScout watches the crypto market the way a junior analyst would — except
it never sleeps, never eyeballs numbers, and shows its work. Every cycle it
pulls live data from the CoinMarketCap Pro API, computes a set of
**deterministic, reproducible signals**, and publishes:

1. a **Markdown market brief** a human can act on (regime call, liquid top
   movers, volume surges cross-checked against price, watchlist risk flags), and
2. a **JSON alert stream** other automations can consume.

The same engine also ships as an **MCP server**, so any MCP-compatible LLM
assistant can pull live CMC market data through five tools:
`market_overview`, `top_movers`, `asset_snapshot`, `screen_assets`,
`budget_status`.

No LLM is required for the core agent — the analysis is computed, not
hallucinated. If you configure an OpenAI-compatible endpoint, the agent
optionally polishes the brief's prose (numbers untouched), but it never
depends on it.

## Quickstart

```bash
pip install -r requirements.txt

# Offline demo (bundled fixtures, no key needed):
python3 run_agent.py --offline

# Live run (free Basic key is enough — https://coinmarketcap.com/api/):
export CMC_API_KEY=your_key_here
python3 run_agent.py                       # one cycle
python3 run_agent.py --watch 900           # automation mode: brief every 15 min
python3 run_agent.py --symbols BTC,ETH,SOL,BNB --limit 300

# MCP server (stdio):
python3 run_mcp.py
```

MCP client config example (Claude Desktop / Claude Code):

```json
{
  "mcpServers": {
    "marketscout": {
      "command": "python3",
      "args": ["/path/to/marketscout-agent/run_mcp.py"],
      "env": { "CMC_API_KEY": "your_key_here" }
    }
  }
}
```

## What one cycle does

| Step | Endpoint | Used for |
|------|----------|----------|
| 0 | `GET /v1/key/info` | budget check: plan + credits left (free, 0 credits) |
| 1 | `GET /v1/cryptocurrency/listings/latest` | top-200 universe: movers, surges, screening |
| 2 | `GET /v1/global-metrics/quotes/latest` | regime call: total market cap + 24h change, BTC/ETH dominance + drift |
| 3 | `GET /v1/cryptocurrency/quotes/latest` | watchlist snapshots |
| 4 | `GET /v2/cryptocurrency/info` | watchlist tags/descriptions from metadata |

Total cost per cycle: **5 calls (one free), ~5 credits** — cheap enough to run
every few minutes on the free tiers.

### Signals (all in `marketscout/signals.py`, all unit-tested)

- **Liquidity-floored movers** — 24h gainers/losers with a $1M volume floor and
  stablecoins excluded, so a +44% move on $12k volume never tops the list.
- **Volume surges, confirmed or not** — a surge is only "confirmed" if price
  agrees; an unconfirmed surge is flagged as a fade candidate.
- **Regime classification** — risk-on / risk-off / sideways from total market
  cap 24h change + BTC dominance drift (rotation direction included).
- **Risk flags** — e.g. a ≥10% move on turnover < 2% of market cap
  ("unconfirmed move"), volume > market cap ("churn risk"), 1h-vs-24h trend
  disagreement ("possible reversal").

Sample output (from the bundled fixtures): [`demo/sample-brief.md`](demo/sample-brief.md) ·
[`demo/sample-alerts.json`](demo/sample-alerts.json)

## Evidence of a real API call

```bash
CMC_API_KEY=... python3 scripts/capture_evidence.py
```

writes the real requests (key redacted) and their full JSON responses to
`evidence/` with a summary — the same code path the agent itself uses.

## Tests

```bash
python3 -m unittest discover -s tests -v   # 12 tests, fully offline
```

## What the API made possible — and where it got in the way

Short version (full note in [`API_FEEDBACK.md`](API_FEEDBACK.md)): one
listings call carrying price, three change windows, volume and volume-change
made the whole signal engine possible in a handful of calls, and the free
`/v1/key/info` endpoint lets the agent watch its own budget. The friction:
two official docs describe the credit math differently, and the listings
payload carries no tags — stablecoin detection needs either a second
metadata call or a heuristic.

## Layout

```
marketscout/   client.py (API) · signals.py (analysis) · agent.py · mcp_server.py
run_agent.py   agent entry point        run_mcp.py   MCP server entry point
demo/          fixtures + sample outputs + demo script + video script
scripts/       capture_evidence.py (real-call evidence for submissions)
tests/         offline unit tests
```

## License

MIT. Built by Zynth Labs for the Build with CMC API Hackathon Round 2.
Not financial advice.
