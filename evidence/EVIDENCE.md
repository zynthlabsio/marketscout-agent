# Evidence of real CoinMarketCap API calls

Captured: 2026-12-07T07:32:53.496124+00:00

Base URL: https://pro-api.coinmarketcap.com (header `X-CMC_PRO_API_KEY`, key redacted)

- `GET /v1/key/info?` -> `call-1_v1_key_info.json` (credits: 0)
- `GET /v1/cryptocurrency/listings/latest?start=1&limit=5&convert=USD` -> `call-2_v1_cryptocurrency_listings_latest.json` (credits: 1)
- `GET /v1/global-metrics/quotes/latest?convert=USD` -> `call-3_v1_global-metrics_quotes_latest.json` (credits: 1)
- `GET /v1/cryptocurrency/quotes/latest?symbol=BTC,ETH,SOL` -> `call-4_v1_cryptocurrency_quotes_latest.json` (credits: 1)
- `GET /v2/cryptocurrency/info?symbol=BTC,ETH,SOL` -> `call-5_v2_cryptocurrency_info.json` (credits: 1)

Total: 5 calls, 4 credits.

## Live agent run (2026-12-07 07:35 UTC)

The MarketScout agent itself was run live: `marketscout.agent.build_brief`
(the same code path as `python3 run_agent.py`) executed against the live API
and produced:

- `live-brief-20261207-073522.md` — the live market brief (5 calls, 4 credits,
  10 alerts; budget line in the brief: 14,992 credits left this month)
- `live-alerts-20261207-073522.json` — the alert stream from that run

Honest method note: `run_agent.py` normally reads the raw key from the
`CMC_API_KEY` env var. Here the key is held in a Secure Vault and is never
exported, so the run used the client's supported transport injection: every
HTTP call was routed through the `custom.coinmarketcap` connector helper,
which attaches the key as a surrogate that is swapped for the real key only
on the approved host (`pro-api.coinmarketcap.com`). The agent logic, signals
and output format are the repo's own, unmodified; only the transport carrying
the credential differs. The raw key was never printed, logged, or written to
disk.
