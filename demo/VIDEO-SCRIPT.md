# Demo video script (~90 seconds, English narration)

Record: terminal at 120+ columns, font large. Run `bash demo/run_demo.sh`
(offline fixtures) or the live commands noted per scene. Narration is written
for a natural pro TTS voice or a human read — keep the pace relaxed.

| # | Screen | Narration |
|---|--------|-----------|
| 1 | Repo README top | "This is MarketScout — an autonomous market-intelligence agent built on the CoinMarketCap API, for the AI Agents and Automation track." |
| 2 | `python3 run_agent.py --offline` output starts | "One agent cycle makes four data calls — listings, global metrics, quotes, and metadata — plus a free budget check against the key-info endpoint. From those it computes everything you are about to see — no LLM in the loop, every number reproducible." |
| 3 | Brief: regime line + movers table | "It opens with a regime call — risk-on, risk-off, or sideways — from total market cap and Bitcoin dominance. Then the liquid top movers. Notice the plus-forty-four-percent token is *not* on this list: it traded twelve thousand dollars of volume, so the liquidity floor filtered it out." |
| 4 | Brief: volume surges + watchlist | "Volume surges are cross-checked against price — NEAR's volume nearly tripled while price fell, so the brief flags it as unconfirmed. The watchlist adds metadata tags and risk flags, like a big move on thin turnover." |
| 5 | `out/alerts-*.json` | "Every signal is also emitted as JSON alerts, so other automations — a chat bot, a cron job, a trading journal — can consume the agent's output directly." |
| 6 | MCP demo (run_demo.sh part 2) | "The same engine ships as an MCP server. Any MCP-compatible assistant can call market_overview, top_movers, asset_snapshot, or screen_assets and get live CoinMarketCap data in front of the model." |
| 7 | README endpoints + feedback section | "Five endpoints, about five credits per cycle, twelve unit tests. What the API made possible — and the places it got in the way — are written up in API_FEEDBACK.md. Thanks for watching." |

Production notes:
- If recording with a real key, replace `--offline` with a live run and show
  `evidence/EVIDENCE.md` in scene 2 for the real-call proof.
- Keep the final video under 2 minutes; upload as unlisted/public per the
  submission pack instructions.
