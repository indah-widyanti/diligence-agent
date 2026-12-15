#!/usr/bin/env python3
"""Diligence — token due-diligence agent (Superteam 'Long Tail' track).

Usage:
  python3 run.py bonk                 # by ticker / name / Coingecko id
  python3 run.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # by Solana mint

Writes a source-tagged memo to output/memo_<symbol>_<date>.md and the raw API
snapshot next to it, so the memo can be re-derived and audited.

No API key needed (free public tier). If COINGECKO_API_KEY is set in the
environment (the hackathon Analyst key), the Pro API host is used instead.
Never commit a key.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from src.analyze import analyze          # noqa: E402
from src.client import CoingeckoClient, FetchError, GeckoTerminalClient  # noqa: E402
from src.memo import render               # noqa: E402

BASE58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
OUT = Path(__file__).parent / "output"


def resolve(cg: CoingeckoClient, gt: GeckoTerminalClient, query: str):
    """Return (coin_id, mint_address_or_None)."""
    if BASE58.match(query):
        tok = gt.token(query)
        if tok and (tok.get("data") or {}).get("attributes", {}).get("coingecko_coin_id"):
            return tok["data"]["attributes"]["coingecko_coin_id"], query
        raise SystemExit(f"mint {query}: no Coingecko coin found for this Solana token")
    res = cg.search(query) or {}
    coins = res.get("coins") or []
    if not coins:
        raise SystemExit(f"no Coingecko coin matches '{query}'")
    q = query.lower()
    for c in coins:  # prefer exact symbol, then exact id, then first hit
        if (c.get("symbol") or "").lower() == q:
            return c["id"], None
    for c in coins:
        if c.get("id") == q:
            return c["id"], None
    return coins[0]["id"], None


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    query = sys.argv[1].strip()
    cg, gt = CoingeckoClient(), GeckoTerminalClient()

    coin_id, mint = resolve(cg, gt, query)
    coin = cg.coin(coin_id)
    if mint is None:
        mint = ((coin.get("platforms") or {}).get("solana")) or None
    chart = cg.market_chart(coin_id, days=90)

    # comparables: prefer the most specific category (meme > solana > first listed)
    def _rank(name: str) -> int:
        n = name.lower()
        if "meme" in n:
            return 0
        if "solana" in n:
            return 1
        return 2

    category_markets = None
    cats = cg.categories_list() or []
    name_to_id = {c.get("name"): c.get("category_id") for c in cats}
    for name in sorted(coin.get("categories") or [], key=_rank):
        cid = name_to_id.get(name)
        if cid:
            category_markets = cg.markets_by_category(cid)
            if category_markets:
                break

    gt_token = gt_pools = gt_holders = None
    if mint:
        gt_token = gt.token(mint)
        gt_pools = gt.token_pools(mint)
        gt_holders = gt.top_holders(mint)  # None on free tier (401) — recorded as a gap

    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sources = [f"Coingecko: {c}" for c in cg.calls] + \
              [f"Coingecko Onchain: {c}" for c in gt.calls]
    bundle = {"coin": coin, "chart": chart, "category_markets": category_markets,
              "gt_token": gt_token, "gt_pools": gt_pools, "gt_holders": gt_holders,
              "mint": mint, "fetched_at": fetched_at, "sources": sources}

    result = analyze(bundle)
    memo = render(result)

    OUT.mkdir(parents=True, exist_ok=True)
    day = fetched_at[:10]
    memo_path = OUT / f"memo_{result['symbol'].lower()}_{day}.md"
    raw_path = OUT / f"raw_{result['symbol'].lower()}_{day}.json"
    memo_path.write_text(memo, encoding="utf-8")
    raw_path.write_text(json.dumps(bundle, indent=1, default=str), encoding="utf-8")

    print(f"token:   {result['name']} ({result['symbol']})  id={coin_id}  mint={mint}")
    print(f"verdict: {result['verdict']}  flags={[k for k, _ in result['flags']]}")
    print(f"memo:    {memo_path}")
    print(f"raw:     {raw_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FetchError as e:
        print(f"fetch failed (fail-closed, no memo written): {e}", file=sys.stderr)
        raise SystemExit(1)
