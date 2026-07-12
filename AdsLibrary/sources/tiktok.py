"""AdSource adapter over the TikTok Commercial Content API."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Creative,
    Metrics,
    Platform,
)
from AdsLibrary.tiktok_api import TikTokCommercialContentAPI


class TikTokSource(AdSource):
    """TikTok Commercial Content API as a normalized ad source.

    Supports keyword search, advertiser (business) search, and search by
    advertiser id. Provides reach metrics but **no contacts** (TikTok ad
    payloads carry no ad text). Requires an approved research client.
    """

    platform = Platform.TIKTOK

    def __init__(self, client_key: Optional[str] = None,
                 client_secret: Optional[str] = None, **client_kwargs):
        self.client = TikTokCommercialContentAPI(
            client_key=client_key, client_secret=client_secret, **client_kwargs
        )

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=True,
            page_search=True,          # by advertiser_business_ids
            advertiser_search=True,
            metrics=True,              # reach only (no spend/impressions)
            contacts=False,            # TikTok ad payloads have no text/contacts
            commercial_ads=True,
            political_ads=True,
            requires_auth=True,
            notes=(
                "Commercial Content Library (EU-first coverage). Reach only, no "
                "spend; no ad text so no contact mining. One country_code per query."
            ),
        )

    def search_advertisers(self, name: str, *, max_count: int = 10, **kwargs) -> list[Advertiser]:
        advertisers = self.client.query_advertisers(name, max_count=max_count)
        return [
            Advertiser(
                id=str(a["business_id"]),
                name=a.get("business_name"),
                platform=Platform.TIKTOK,
                raw=a,
            )
            for a in advertisers
            if a.get("business_id") is not None
        ]

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        self._validate_query(query)
        kwargs = dict(
            search_term=query.keyword,
            search_type="exact_phrase" if query.exact else None,
            country_code=_single_country(query.countries),
            date_min=query.date_min,
            date_max=query.date_max,
            max_results=query.limit,
        )
        if query.advertiser_ids:
            kwargs["advertiser_business_ids"] = [
                int(i) for i in query.advertiser_ids if str(i).isdigit()
            ]
        for raw in self.client.iter_ads(**kwargs):
            yield self._to_ad(raw)

    def _to_ad(self, raw: dict) -> Ad:
        ad = raw.get("ad") or {}
        adv = raw.get("advertiser") or {}

        videos = [v.get("url") for v in (ad.get("videos") or []) if v.get("url")]
        creative = Creative(images=list(ad.get("image_urls") or []), videos=videos)

        reach = (ad.get("reach") or {}).get("unique_users_seen")
        metrics = Metrics(reach=_parse_count(reach)) if reach else None

        return Ad(
            platform=Platform.TIKTOK,
            id=str(ad["id"]) if ad.get("id") is not None else None,
            advertiser=Advertiser(
                id=str(adv["business_id"]) if adv.get("business_id") is not None else None,
                name=adv.get("business_name"),
                platform=Platform.TIKTOK,
            ),
            creatives=[creative],
            metrics=metrics,
            start_date=ad.get("first_shown_date"),
            stop_date=ad.get("last_shown_date"),
            active=(ad.get("status") == "active"),
            raw=raw,
        )


def _single_country(countries) -> Optional[str]:
    """TikTok takes a single country_code; map ['ALL'] / [] to None."""
    for c in countries or []:
        if c and c != "ALL":
            return c
    return None


def _parse_count(value):
    """Turn TikTok's '11K' / '1.2M' reach strings into an int when possible."""
    if value is None:
        return None
    s = str(value).strip().upper()
    mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
    try:
        if s and s[-1] in mult:
            return int(float(s[:-1]) * mult[s[-1]])
        return int(float(s))
    except (ValueError, TypeError):
        return None
