"""AdSource adapter over the X (Twitter) DSA Ads Repository."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities, UnsupportedCapability
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Creative,
    Metrics,
    Platform,
)
from AdsLibrary.x_api import XAdsRepositoryClient


class XAdsRepositorySource(AdSource):
    """X (Twitter) Ads Repository as a normalized ad source.

    No login required — the whole flow runs on a guest session. Search is by
    advertiser + country + date range (no keyword); EU-only, sparse. The CSV
    export takes a while to build (often minutes).

    CSV columns (confirmed): Advertiser Name, Funding Entity, Creative, Start
    date, End Date, Targeted Segments, Excluded Targeting Segments, Impressions,
    Reach, plus removal/enforcement fields. There is no per-ad id column.
    """

    platform = Platform.X

    def __init__(self, client: Optional[XAdsRepositoryClient] = None,
                 default_geo: str = "DE"):
        self.client = client or XAdsRepositoryClient()
        self.default_geo = default_geo

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=False,
            page_search=False,
            advertiser_search=True,     # by @handle
            metrics=True,               # Impressions + Reach in the export CSV
            contacts=False,
            commercial_ads=True,
            political_ads=True,
            requires_auth=False,        # works on a guest session, no login
            notes=(
                "No login needed. Search by advertiser @handle + country + date "
                "range; ad data via a (slow) CSV export. EU-only, sparse."
            ),
        )

    def search_advertisers(self, name: str, **kwargs) -> list[Advertiser]:
        advertiser = self.client.search_advertiser(name)
        if not advertiser:
            return []
        return [Advertiser(
            id=advertiser["id_str"],
            name=advertiser.get("name"),
            url=f"https://x.com/{advertiser.get('screen_name')}",
            platform=Platform.X,
            raw=advertiser,
        )]

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        # X takes advertiser @handles in advertiser_ids (resolved via search),
        # not page ids, so we validate directly rather than via the base helper.
        if query.keyword and not query.advertiser_ids:
            raise UnsupportedCapability(
                "X has no keyword search; provide advertiser @handle(s) in "
                "advertiser_ids."
            )
        if not query.advertiser_ids:
            raise ValueError("X search needs advertiser @handle(s) in advertiser_ids.")
        geo = _single_country(query.countries) or self.default_geo
        start = query.date_min or "2026-01-01"
        end = query.date_max or "2026-12-31"
        for handle in query.advertiser_ids:
            rows = self.client.search_ads(handle, geo, start, end)
            count = 0
            for row in rows:
                yield self._to_ad(row, handle)
                count += 1
                if query.limit is not None and count >= query.limit:
                    break

    def _to_ad(self, row: dict, handle: str) -> Ad:
        impressions = _get(row, "Impressions")
        reach = _get(row, "Reach")
        metrics = None
        if impressions or reach:
            metrics = Metrics(impressions=impressions, reach=_int(reach))
        return Ad(
            platform=Platform.X,
            id=None,  # the export CSV has no per-ad id
            advertiser=Advertiser(
                name=_get(row, "Advertiser Name") or handle,
                platform=Platform.X,
            ),
            creatives=[Creative(body=_get(row, "Creative"))],
            metrics=metrics,
            start_date=_get(row, "Start date"),
            stop_date=_get(row, "End Date"),
            raw=row,
        )


def _single_country(countries) -> Optional[str]:
    for c in countries or []:
        if c and c != "ALL":
            return c
    return None


def _get(row: dict, *names):
    """Case-insensitive lookup of the first matching column."""
    lower = {k.lower().strip(): v for k, v in row.items()}
    for n in names:
        if n.lower() in lower and lower[n.lower()]:
            return lower[n.lower()]
    return None


def _int(value):
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
