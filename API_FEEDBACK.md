# API feedback — what CoinMarketCap's API made possible, and where it got in the way

*This is the feedback note required by the Build with CMC hackathon, written
from actually building MarketScout against the Pro API.*

## What the API made possible

- **One listings call is nearly the whole product.** `GET /v1/cryptocurrency/listings/latest`
  returns price, 1h/24h/7d/30d change, 24h volume, *volume change*, and market
  cap per asset. Movers, volume-surge detection and screening all run off this
  single response — MarketScout's full analysis cycle is 4 calls / ~5 credits.
- **`volume_change_24h` is a differentiator.** Most free market APIs don't
  expose it; having it server-side turns "volume surge" from a two-poll
  bookkeeping problem into a field read.
- **Global metrics carry their own deltas.** `btc_dominance_24h_percentage_change`
  and `total_market_cap_yesterday_percentage_change` let an agent classify
  market regime and rotation from one call, with no local history to maintain.
- **`/v1/key/info` is free and complete.** Plan, rate limits, and
  credits used/left for the minute, day and month — at 0 credits. An agent
  can check its own remaining budget before every cycle, which is exactly
  what MarketScout does; more APIs should copy this.
- **The error envelope is agent-friendly.** `status.error_code` /
  `error_message` plus per-response `credit_count` make automated retry and
  budgeting straightforward to implement correctly.

## Where it got in the way

- **The credit math is described two different ways in official docs.**
  The authentication guide prices list endpoints as "1 credit per call + 1
  per 100 data points beyond the first 100", while the Academy's credits
  guide says "1 credit per 200 data points returned, rounded up". Both can't
  be the sizing rule; in practice we stopped predicting and just read
  `status.credit_count` empirically. One canonical worked example per
  endpoint would fix this.
- **Listings carry no tags.** The listings payload has no `tags` field, so
  excluding stablecoins from a movers ranking needs either a second
  `/v2/cryptocurrency/info` call per asset or a hard-coded symbol list
  (MarketScout documents its heuristic in `signals.py`). A `tags` auxiliary
  field on listings would remove a whole class of workarounds.
- **Sorting is single-key.** There is no way to ask the API for "top by 24h
  change among assets above $X volume" — the liquidity floor has to be applied
  client-side over a wide (200-row) listing, spending credits on rows that are
  immediately discarded. A server-side `min_volume_24h` filter would cut that.
- **Sandbox vs production hosts are easy to confuse** when skimming the docs
  (`sandbox-api.coinmarketcap.com` keys silently fail on the pro host with a
  generic auth error). A distinct error message for "this looks like a sandbox
  key" would save every new builder one debugging session.
- **The keyless public API's anonymous limit is per-IP.** On shared/NAT
  egress (CI runners, offices, VPNs) `error_code 1022` arrives almost
  immediately, so the keyless tier can't be used to smoke-test an integration
  from those environments — we hit this during this very build and had to
  fall back to recorded fixtures until a key was available.

None of these blocked the build; they are the difference between an agent
that is easy to operate and one that is merely possible.
