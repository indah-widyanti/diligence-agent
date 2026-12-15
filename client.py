"""HTTP clients for Coingecko (free/public tier) and Coingecko Onchain
(GeckoTerminal public API). Standard library only.

Design rules (from our token-radar work):
- This module only fetches. All analysis lives in analyze.py as a pure function.
- Required endpoints raise FetchError on failure (fail closed, never fabricate).
- Optional endpoints (e.g. top_holders, Pro-only on the free tier) return None
  and record the gap instead of raising.
- If COINGECKO_API_KEY is set (the hackathon Analyst key), requests switch to
  the Pro API host. The key is read from the environment only, never committed.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

CG_PUBLIC = "https://api.coingecko.com/api/v3"
CG_PRO = "https://pro-api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
USER_AGENT = "diligence-agent/0.1 (Superteam Long Tail hackathon)"


class FetchError(Exception):
    def __init__(self, url: str, status: int | None, detail: str = ""):
        super().__init__(f"GET {url} failed (status={status}) {detail}")
        self.url = url
        self.status = status


def _get_json(url: str, headers: dict | None = None, optional: bool = False,
              retries: int = 4):
    """GET JSON with retry/backoff on 429/5xx. Returns parsed JSON, or None for
    optional endpoints that answer 401/403/404."""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    delay = 4.0
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if optional and e.code in (401, 403, 404):
                return None
            if e.code == 429 or e.code >= 500:
                if attempt < retries - 1:
                    time.sleep(delay)
                    delay *= 2
                    continue
            raise FetchError(url, e.code) from e
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            raise FetchError(url, None, str(e)) from e
    raise FetchError(url, None, "retries exhausted")


class CoingeckoClient:
    def __init__(self, pace: float = 3.5):
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        self.base = CG_PRO if self.key else CG_PUBLIC
        self.headers = {"x-cg-pro-api-key": self.key} if self.key else {}
        self.pace = pace  # free public tier is rate-limited; pace ourselves
        self.calls: list[str] = []

    def _get(self, path: str, optional: bool = False):
        time.sleep(self.pace)
        url = self.base + path
        self.calls.append(f"GET {path}")
        return _get_json(url, headers=self.headers, optional=optional)

    def search(self, query: str):
        return self._get(f"/search?query={urllib.parse.quote(query)}")

    def coin(self, coin_id: str):
        return self._get(
            f"/coins/{coin_id}?localization=false&tickers=false&market_data=true"
            "&community_data=false&developer_data=false"
        )

    def market_chart(self, coin_id: str, days: int = 90):
        return self._get(
            f"/coins/{coin_id}/market_chart?vs_currency=usd&days={days}"
        )

    def categories_list(self):
        return self._get("/coins/categories/list", optional=True)

    def markets_by_category(self, category_id: str, per_page: int = 6):
        return self._get(
            f"/coins/markets?vs_currency=usd&category={category_id}"
            f"&order=market_cap_desc&per_page={per_page}&page=1"
            "&price_change_percentage=30d",
            optional=True,
        )


class GeckoTerminalClient:
    """Coingecko's onchain data, Solana network.

    Without a key: public GeckoTerminal API. With COINGECKO_API_KEY set:
    Coingecko Pro onchain host (unlocks top_holders on Analyst/Pro plans).
    """

    def __init__(self, pace: float = 2.0):
        self.pace = pace
        self.calls: list[str] = []
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        self.base = CG_PRO + "/onchain" if self.key else GT_BASE
        self.headers = {"x-cg-pro-api-key": self.key} if self.key else {}

    def _get(self, path: str, optional: bool = False):
        time.sleep(self.pace)
        url = self.base + path
        self.calls.append(f"GET {path}")
        return _get_json(url, headers=self.headers, optional=optional)

    def token(self, address: str, network: str = "solana"):
        return self._get(f"/networks/{network}/tokens/{address}", optional=True)

    def token_pools(self, address: str, network: str = "solana"):
        return self._get(f"/networks/{network}/tokens/{address}/pools",
                         optional=True)

    def top_holders(self, address: str, network: str = "solana"):
        # Pro/Analyst-tier on the public API (401 when unauthenticated):
        # optional by design — the memo records the gap instead of guessing.
        return self._get(f"/networks/{network}/tokens/{address}/top_holders",
                         optional=True)
