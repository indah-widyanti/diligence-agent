# Diligence — Token Due-Diligence Agent

Give it a ticker or a Solana mint address. It gathers price history, liquidity,
holder concentration and security/risk flags from Coingecko, then writes a short
due-diligence memo in which **every figure is tagged with the endpoint it came
from**. Anything the data can't support is printed as "unavailable" — the agent
never invents a number.

Built for Superteam Earn's **"Long Tail: AI Agents with Coingecko Data"** track.

## Run it (no installs, no key)

Requires Python 3.10+. Standard library only.

```bash
python3 run.py bonk
python3 run.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # BONK by Solana mint
```

Output lands in `output/`:

- `memo_<symbol>_<date>.md` — the memo (verdict, metrics, flags, comparables)
- `raw_<symbol>_<date>.json` — the raw API snapshot, so the memo can be
  re-derived and audited

Optional: set `COINGECKO_API_KEY` in your environment (see `.env.example`) to
use the Pro API host with higher limits. Never commit a key.

## How Coingecko API is used

- `GET /coins/{id}` — price, market cap, FDV, supply, ATH distance, categories
- `GET /coins/{id}/market_chart?days=90` — 7/30/90d returns, daily volatility
- `GET /coins/markets?category=…` — same-category comparables
- `GET /search` — resolve a ticker/name to a coin id
- Analysis is a pure function (`src/analyze.py`) over these payloads: rule-based
  risk flags (unlock overhang, thin liquidity, single-pool dominance, volume
  anomaly, extreme volatility, holder concentration) and a PASS / WATCH / AVOID
  verdict that lists which rules fired.

## How Solana is used

Solana tokens are analysed through Coingecko's onchain data (GeckoTerminal
public API, Solana network):

- `GET /networks/solana/tokens/{mint}` — resolve a mint to its Coingecko coin
- `GET /networks/solana/tokens/{mint}/pools` — DEX liquidity: per-pool reserves
  and 24h volume, summed for total depth and single-pool concentration
- `GET /networks/solana/tokens/{mint}/top_holders` — holder concentration
  (Analyst/Pro-tier; on the free tier this returns 401 and the memo records the
  gap explicitly instead of estimating)

## Screenshots

Sample memo (BONK, fetched 2026-12-14 with Analyst-tier holder data):
[`output/memo_bonk_2026-12-14.md`](output/memo_bonk_2026-12-14.md) — verdict
WATCH, top-10 holders 40.4% of supply.

![Verdict and market snapshot](docs/screenshots/01-verdict-snapshot.png)

![Solana DEX liquidity and holder concentration](docs/screenshots/02-liquidity-holders.png)

![Risk flags and same-category comparables](docs/screenshots/03-risk-comparables.png)

## Built during the hackathon

This project was built from scratch during the hackathon window (from 1 Dec
2026). Data: Coingecko API + Coingecko Onchain. Attribution per the Coingecko
attribution guide. Research only — not financial advice.
