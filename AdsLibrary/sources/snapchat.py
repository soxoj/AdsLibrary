"""AdSource adapter over the Snapchat Political Ads Library."""

from __future__ import annotations

from typing import Iterator, Optional

from AdsLibrary.core.base import AdSource, SourceCapabilities, UnsupportedCapability
from AdsLibrary.core.models import (
    Ad,
    AdQuery,
    Advertiser,
    Contacts,
    Creative,
    Metrics,
    Platform,
)
from AdsLibrary.snapchat_api import SnapchatPoliticalAdsClient


class SnapchatPoliticalAdsSource(AdSource):
    """Snapchat Political Ads Library as a normalized ad source.

    No auth. **Political/issue ads only** (Snap has no commercial library).
    Keyword search matches ad metadata (org/committee/candidate), not creative
    text. Provides spend/impressions and the advertiser billing address.
    An empty query browses the whole dump for the year.
    """

    platform = Platform.SNAPCHAT

    def __init__(self, client: Optional[SnapchatPoliticalAdsClient] = None,
                 years: Optional[list] = None):
        self.client = client or SnapchatPoliticalAdsClient()
        self.years = years  # default: current year

    @property
    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            keyword_search=True,       # matches metadata fields (no creative text)
            page_search=False,
            advertiser_search=False,   # no advertiser-id system; filter by keyword
            metrics=True,              # spend + impressions
            contacts=True,             # billing address
            commercial_ads=False,      # political/issue only
            political_ads=True,
            requires_auth=False,
            notes=(
                "Political ads only, from yearly CSV dumps. Keyword matches "
                "org/committee/candidate metadata, not creative text."
            ),
        )

    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        if query.advertiser_ids:
            raise UnsupportedCapability(
                "Snapchat has no advertiser-id search; use a keyword "
                "(it matches the organization name too)."
            )
        rows = self.client.search(
            keyword=query.keyword, years=self.years, limit=query.limit
        )
        for row in rows:
            yield self._to_ad(row)

    def _to_ad(self, row: dict) -> Ad:
        creative_url = row.get("CreativeUrl")
        return Ad(
            platform=Platform.SNAPCHAT,
            id=row.get("ADID"),
            url=creative_url,
            advertiser=Advertiser(
                name=row.get("OrganizationName"),
                platform=Platform.SNAPCHAT,
            ),
            creatives=[Creative(images=[creative_url] if creative_url else [])],
            metrics=Metrics(
                spend=row.get("Spend"),
                impressions=row.get("Impressions"),
                currency=row.get("Currency Code"),
            ),
            contacts=Contacts(
                addresses=[row["BillingAddress"]] if row.get("BillingAddress") else []
            ),
            start_date=_date(row.get("StartDate")),
            stop_date=_date(row.get("EndDate")),
            countries=[row["CountryCode"]] if row.get("CountryCode") else [],
            raw=row,
        )


def _date(value):
    """'2026/06/01 12:00:00Z' -> '2026-06-01' (or None)."""
    if not value:
        return None
    return value.split(" ", 1)[0].replace("/", "-")
