"""Google Ads Transparency Center client (internal RPC, no API key).

Google has no public Ad Library API, so this talks to the same private
``/anji/_/rpc/`` endpoints the Transparency Center web app uses. No auth is
required. Flow:

  1. ``search_advertisers(name)`` -> advertiser ids (via ``SearchSuggestions``)
  2. ``get_creatives(advertiser_id)`` -> that advertiser's ads (``SearchCreatives``)
  3. ``get_creative_detail(...)`` -> one ad's details (``GetCreativeById``)

There is **no ad-text keyword search** — Google only searches by advertiser /
domain. Results carry no ad text, so contacts cannot be mined.

Reverse-engineered request shapes (protobuf-JSON with numeric keys) confirmed
live against the real endpoints.
"""

import json
from datetime import datetime, timezone

import requests


class GoogleAdsTransparencyError(Exception):
    """Raised when an Ads Transparency RPC call fails."""


class GoogleAdsTransparencyClient:
    BASE_URL = "https://adstransparency.google.com/anji/_/rpc"
    SUGGEST_EP = "SearchService/SearchSuggestions"
    CREATIVES_EP = "SearchService/SearchCreatives"
    DETAIL_EP = "LookupService/GetCreativeById"

    # Observed creative "format" codes (field 4).
    FORMATS = {1: "text", 2: "image", 3: "video"}

    def __init__(self, timeout=40, session=None):
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
            ),
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://adstransparency.google.com",
            "Referer": "https://adstransparency.google.com/",
            "X-Same-Domain": "1",
        })

    # ------------------------------------------------------------------ #
    # Low-level RPC                                                      #
    # ------------------------------------------------------------------ #
    def _rpc(self, endpoint, payload):
        url = f"{self.BASE_URL}/{endpoint}"
        resp = self.session.post(
            url,
            params={"authuser": "0"},
            data={"f.req": json.dumps(payload)},
            timeout=self.timeout,
        )
        try:
            data = resp.json()
        except ValueError:
            raise GoogleAdsTransparencyError(
                f"Non-JSON response (HTTP {resp.status_code}) from {endpoint}: "
                f"{resp.text[:200]}"
            )
        if isinstance(data, dict) and "2" in data and "5" in data and "1" not in data:
            # Google error envelope: {"2": "<message>", "5": <http>, ...}
            raise GoogleAdsTransparencyError(str(data.get("2"))[:300])
        return data

    # ------------------------------------------------------------------ #
    # Public API                                                        #
    # ------------------------------------------------------------------ #
    def search_advertisers(self, query, limit=10):
        """Resolve advertisers by name. Returns list of normalized dicts."""
        if not query:
            raise ValueError("query is required")
        data = self._rpc(self.SUGGEST_EP, {"1": query, "2": limit, "3": 10})
        out = []
        for item in data.get("1", []):
            node = item.get("1", {})
            advertiser_id = node.get("2")
            if advertiser_id:
                out.append({
                    "advertiser_id": advertiser_id,
                    "name": node.get("1"),
                    "country": node.get("3"),
                })
        return out

    def get_creatives(self, advertiser_id, limit=40, regions=None):
        """Return raw creative dicts for an advertiser (first page)."""
        inner = {"12": {"1": "", "2": True}, "13": {"1": [advertiser_id]}}
        if regions:
            inner["8"] = list(regions)
        payload = {"2": limit, "3": inner, "7": {"1": 1}}
        data = self._rpc(self.CREATIVES_EP, payload)
        return data.get("1", [])

    def get_creative_detail(self, advertiser_id, creative_id):
        """Return raw detail for a single creative."""
        return self._rpc(
            self.DETAIL_EP,
            {"1": advertiser_id, "2": creative_id, "5": {"1": 1}},
        )

    # ------------------------------------------------------------------ #
    # Parsing helpers                                                    #
    # ------------------------------------------------------------------ #
    @classmethod
    def parse_creative(cls, raw):
        """Flatten a raw creative into a friendly dict."""
        advertiser_id = raw.get("1")
        creative_id = raw.get("2")
        preview_url = (((raw.get("3") or {}).get("1")) or {}).get("4")
        return {
            "creative_id": creative_id,
            "advertiser_id": advertiser_id,
            "advertiser_name": raw.get("12"),
            "format": cls.FORMATS.get(raw.get("4"), raw.get("4")),
            "preview_url": preview_url,
            "first_shown": _ts_to_date((raw.get("6") or {}).get("1")),
            "last_shown": _ts_to_date((raw.get("7") or {}).get("1")),
            "transparency_url": (
                f"https://adstransparency.google.com/advertiser/{advertiser_id}"
                f"/creative/{creative_id}" if advertiser_id and creative_id else None
            ),
        }


def _ts_to_date(value):
    """Unix-seconds string -> 'YYYY-MM-DD' (or None)."""
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OSError):
        return None
