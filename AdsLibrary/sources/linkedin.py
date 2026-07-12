"""AdSource adapter over the LinkedIn Ad Library."""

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
from AdsLibrary.linkedin_api import LinkedInAdLibraryClient


class LinkedInAdLibrarySource(AdSource):
    """LinkedIn Ad Library as a normalized ad source.

    No auth. Supports free-text **keyword search** (server-rendered results).
    Search cards give a truncated commentary preview and the advertiser; the
    full text / paying entity is on the detail page (use ``enrich=True`` or the
    low-level client). No paid metrics; no contact mining by default.
    """

    platform = Platform.LINKEDIN

    def __init__(self, client: Optional[LinkedInAdLibraryClient] = None, enrich: bool = False):
        self.client = client or LinkedInAdLibraryClient()
        self.enrich = enrich  # fetch each ad's detail page for full fields

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=True,
            page_search=False,
            advertiser_search=False,
            metrics=False,
            contacts=False,
            commercial_ads=True,
            political_ads=True,
            requires_auth=False,
            notes=(
                "Server-rendered Ad Library. Keyword search only (first page); "
                "search text is truncated unless enrich=True fetches detail pages."
            ),
        )

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        self._validate_query(query)
        for raw in self.client.search_ads(keyword=query.keyword, limit=query.limit):
            if self.enrich:
                try:
                    raw = {**raw, **self.client.get_ad_detail(raw["ad_id"])}
                except Exception:
                    pass  # fall back to the search-card fields
            yield self._to_ad(raw)

    def _to_ad(self, raw: dict) -> Ad:
        return Ad(
            platform=Platform.LINKEDIN,
            id=raw.get("ad_id"),
            url=raw.get("detail_url"),
            advertiser=Advertiser(
                name=raw.get("advertiser"),
                platform=Platform.LINKEDIN,
            ),
            creatives=[Creative(body=raw.get("text"))],
            raw=raw,
        )
