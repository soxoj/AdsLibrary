"""AdSource adapter over the Google Ads Transparency Center."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Creative,
    Platform,
)
from AdsLibrary.google_api import GoogleAdsTransparencyClient


class GoogleAdsTransparencySource(AdSource):
    """Google Ads Transparency Center as a normalized ad source.

    No auth required. Searches by advertiser (name -> advertiser id -> ads); it
    has **no ad-text keyword search** and ad payloads carry no text, so contacts
    cannot be mined. Use :meth:`find_ads_by_advertiser_name` for name->ads.
    """

    platform = Platform.GOOGLE

    def __init__(self, client: Optional[GoogleAdsTransparencyClient] = None):
        self.client = client or GoogleAdsTransparencyClient()

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=False,      # no ad-text search, only advertiser/domain
            page_search=True,          # by advertiser id
            advertiser_search=True,
            metrics=False,
            contacts=False,            # no ad text in payload
            commercial_ads=True,
            political_ads=True,
            requires_auth=False,
            notes=(
                "Internal RPC scraping. Search by advertiser only (no ad-text "
                "keyword search); first page of creatives; no contacts."
            ),
        )

    def search_advertisers(self, name: str, *, limit: int = 10, **kwargs) -> list[Advertiser]:
        return [
            Advertiser(
                id=a["advertiser_id"],
                name=a.get("name"),
                platform=Platform.GOOGLE,
                raw=a,
            )
            for a in self.client.search_advertisers(name, limit=limit)
        ]

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        self._validate_query(query)  # raises if a bare keyword search is asked
        for advertiser_id in query.advertiser_ids:
            raw_creatives = self.client.get_creatives(advertiser_id)
            count = 0
            for raw in raw_creatives:
                yield self._to_ad(raw)
                count += 1
                if query.limit is not None and count >= query.limit:
                    break

    def _to_ad(self, raw: dict) -> Ad:
        c = self.client.parse_creative(raw)
        return Ad(
            platform=Platform.GOOGLE,
            id=c["creative_id"],
            url=c["transparency_url"],
            advertiser=Advertiser(
                id=c["advertiser_id"],
                name=c.get("advertiser_name"),
                platform=Platform.GOOGLE,
            ),
            creatives=[Creative(images=[c["preview_url"]] if c.get("preview_url") else [])],
            start_date=c.get("first_shown"),
            stop_date=c.get("last_shown"),
            raw=raw,
        )
