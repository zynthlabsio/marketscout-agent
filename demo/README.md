# Demo fixtures — offline mode

The `fixture_*.json` files in this folder are **recorded example payloads**
that follow the real CoinMarketCap Pro API response schema. They exist so
anyone (including judges) can run MarketScout end-to-end without an API key:

```bash
python3 run_agent.py --offline
CMC_OFFLINE=1 python3 run_mcp.py
```

They are illustrative data for the demo, **not** live market data and not a
real API response capture. For visible evidence of a real API call, run
`scripts/capture_evidence.py` with a real key — it writes the actual request
and response into `evidence/` (see the main README).

`sample-brief.md` and `sample-alerts.json` are the exact outputs the agent
produces from these fixtures.
