"""AdSource adapter over the scraping-based FacebookAdsLibrary client."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Contacts,
    Creative,
    Platform,
)
from AdsLibrary.main import FacebookAdsLibrary


class MetaScraperSource(AdSource):
    """Internal-endpoint Meta scraper as a normalized ad source.

    No auth required and covers all commercial ads worldwide, but it searches
    *by page* only — it cannot keyword-search ad text. It can, however, resolve
    an advertiser by name (typeahead), so :meth:`find_ads_by_advertiser_name`
    works end to end.
    """

    platform = Platform.META

    def __init__(self, client: Optional[FacebookAdsLibrary] = None):
        # The real client opens a network session in __init__; build it lazily.
        self._client = client

    @property
    def client(self) -> FacebookAdsLibrary:
        if self._client is None:
            self._client = FacebookAdsLibrary()
        return self._client

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=True,
            page_search=True,
            advertiser_search=True,
            metrics=False,
            contacts=True,
            commercial_ads=True,
            political_ads=True,
            requires_auth=False,
            notes=(
                "Parses the server-rendered Relay payload (first page, ~30 ads). "
                "Keyword search and page search supported; no paid metrics."
            ),
        )

    def search_advertisers(self, name: str, **kwargs) -> list[Advertiser]:
        page_id = self.client.get_company_id(name)
        if not page_id:
            return []
        return [Advertiser(id=str(page_id), name=name, platform=Platform.META)]

    def advertiser_from_url(self, url: str) -> Optional[Advertiser]:
        """Resolve an advertiser from a public Facebook page URL."""
        page_id = self.client.get_page_id_by_url(url)
        return Advertiser(id=str(page_id), url=url, platform=Platform.META) if page_id else None

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        self._validate_query(query)
        if query.advertiser_ids:
            for page_id in query.advertiser_ids:
                result = self.client.get_ads(str(page_id))
                yield from self._results_to_ads(result, page_id=str(page_id))
        elif query.keyword:
            result = self.client.search_ads_by_keyword(query.keyword)
            yield from self._results_to_ads(result, page_id=None)

    def _results_to_ads(self, result: Optional[dict], page_id: Optional[str]):
        if not result:
            return
        for raw in result.get("Ads", []):
            yield self._to_ad(raw, page_id)

    def _to_ad(self, raw: dict, page_id: Optional[str]) -> Ad:
        creative = Creative(
            title=raw.get("Ad Title"),
            body=raw.get("Ad Body"),
            images=_media_urls(raw.get("Ad Image")),
            videos=_media_urls(raw.get("Ad Video")),
        )
        contacts = Contacts(
            emails=_listify(raw.get("Email")),
            phones=_listify(raw.get("Phone")),
            websites=_listify(raw.get("Website")),
            addresses=_listify(raw.get("Address")),
        )
        return Ad(
            platform=Platform.META,
            id=raw.get("Ad Archive Id") or _ad_id_from_url(raw.get("Ad Link")),
            url=raw.get("Ad Link"),
            advertiser=Advertiser(
                id=raw.get("Page Id") or page_id,
                name=raw.get("Page Name"),
                platform=Platform.META,
            ),
            creatives=[creative],
            contacts=contacts,
            raw=raw,
        )


def _listify(value) -> list[str]:
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def _media_urls(media) -> list[str]:
    """Pull non-empty URL values out of the scraper's image/video dicts."""
    if not isinstance(media, dict):
        return []
    return [v for v in media.values() if isinstance(v, str) and v.startswith("http")]


def _ad_id_from_url(url) -> Optional[str]:
    if not url or "?id=" not in url:
        return None
    return url.split("?id=", 1)[1].split("&", 1)[0]
