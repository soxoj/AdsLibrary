"""AdSource adapter over the official Meta Graph API client."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Contacts,
    Creative,
    Metrics,
    Platform,
)
from AdsLibrary.graph_api import MetaAdLibraryGraphAPI


class MetaGraphSource(AdSource):
    """Official Meta Ad Library Graph API as a normalized ad source.

    Supports true keyword search and metrics, but requires an access token, and
    (per Meta policy) broad commercial keyword search only returns EU-delivered
    ads — elsewhere keyword search is effectively political-only.
    """

    platform = Platform.META

    def __init__(self, access_token: Optional[str] = None, **client_kwargs):
        self.client = MetaAdLibraryGraphAPI(access_token=access_token, **client_kwargs)

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=True,
            page_search=True,
            advertiser_search=False,  # Graph API has no page typeahead
            metrics=True,
            contacts=True,
            commercial_ads=True,
            political_ads=True,
            requires_auth=True,
            max_advertiser_ids=10,
            notes=(
                "Commercial keyword search is EU-only; spend/impressions/"
                "demographics populated only for political ads; EU reach/"
                "targeting only for EU-delivered ads."
            ),
        )

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        self._validate_query(query)

        kwargs = dict(
            ad_reached_countries=query.countries or "ALL",
            ad_active_status=query.active_status.value,
            ad_delivery_date_min=query.date_min,
            ad_delivery_date_max=query.date_max,
            media_type=query.media_type,
            publisher_platforms=query.publisher_platforms or None,
            languages=query.languages or None,
            max_results=query.limit,
        )
        ad_type = "POLITICAL_AND_ISSUE_ADS" if query.political else "ALL"

        if query.advertiser_ids:
            raw_ads = self.client.search_by_page(
                query.advertiser_ids,
                search_terms=query.keyword,
                search_type=self._search_type(query),
                ad_type=ad_type,
                **kwargs,
            )
        else:
            raw_ads = self.client.search_by_keyword(
                query.keyword,
                exact=query.exact,
                ad_type=ad_type,
                **kwargs,
            )

        for raw in raw_ads:
            yield self._to_ad(raw)

    @staticmethod
    def _search_type(query: AdQuery) -> Optional[str]:
        if not query.keyword:
            return None
        return "KEYWORD_EXACT_PHRASE" if query.exact else "KEYWORD_UNORDERED"

    def _to_ad(self, raw: dict) -> Ad:
        contacts = self.client.extract_contacts(raw)
        creative = Creative(
            title=_first(raw.get("ad_creative_link_titles")),
            body=_first(raw.get("ad_creative_bodies")),
            caption=_first(raw.get("ad_creative_link_captions")),
            description=_first(raw.get("ad_creative_link_descriptions")),
        )
        metrics = None
        if any(raw.get(k) for k in ("spend", "impressions", "currency", "eu_total_reach")):
            metrics = Metrics(
                spend=raw.get("spend"),
                impressions=raw.get("impressions"),
                reach=_as_int(raw.get("eu_total_reach")),
                currency=raw.get("currency"),
            )
        advertiser = Advertiser(
            id=raw.get("page_id"),
            name=raw.get("page_name"),
            platform=Platform.META,
        )
        return Ad(
            platform=Platform.META,
            id=raw.get("id"),
            url=raw.get("ad_snapshot_url"),
            advertiser=advertiser,
            creatives=[creative],
            contacts=Contacts(
                emails=contacts["emails"],
                phones=contacts["phones"],
                websites=contacts["websites"],
            ),
            metrics=metrics,
            start_date=raw.get("ad_delivery_start_time"),
            stop_date=raw.get("ad_delivery_stop_time"),
            active=raw.get("ad_delivery_stop_time") in (None, ""),
            publisher_platforms=raw.get("publisher_platforms") or [],
            languages=raw.get("languages") or [],
            raw=raw,
        )


def _first(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
