"""The common ``AdSource`` interface every platform adapter implements.

Platforms differ a lot in what they expose (keyword vs advertiser-only search,
metrics vs none, auth vs open). Rather than a lowest-common-denominator API,
each source *declares* what it can do via :class:`SourceCapabilities`, and the
base class enforces those declarations — asking a source for something it does
not support raises :class:`UnsupportedCapability` instead of failing obscurely
or returning misleading data.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterator, Optional

from .models import Ad, AdQuery, Advertiser, Platform


class AdSourceError(Exception):
    """Base error for any ad source."""


class UnsupportedCapability(AdSourceError):
    """Raised when a query needs a capability the source does not provide."""


@dataclass(frozen=True)
class SourceCapabilities:
    """Self-description of what an :class:`AdSource` can do."""

    keyword_search: bool = False       # free-text search of ad creative text
    page_search: bool = False          # fetch ads by advertiser/page id
    advertiser_search: bool = False    # resolve an advertiser by name
    metrics: bool = False              # spend / impressions / reach
    contacts: bool = False             # email / phone / website mining
    commercial_ads: bool = True        # covers commercial ads
    political_ads: bool = True         # covers political / issue ads
    requires_auth: bool = False        # needs a token / credentials
    max_advertiser_ids: Optional[int] = None  # cap per query, if any
    notes: str = ""


class AdSource(ABC):
    """Abstract base for all ad-library backends."""

    platform: Platform

    # -- capability contract ------------------------------------------- #
    @property
    @abstractmethod
    def capabilities(self) -> SourceCapabilities:
        ...

    @abstractmethod
    def search_ads(self, query: AdQuery) -> Iterator[Ad]:
        """Yield normalized :class:`Ad` objects matching ``query``."""

    def search_advertisers(self, name: str, **kwargs) -> list[Advertiser]:
        """Resolve an advertiser by name. Override where supported."""
        raise UnsupportedCapability(
            f"{self.__class__.__name__} cannot search advertisers by name"
        )

    # -- convenience built on the primitives --------------------------- #
    def search(self, keyword: Optional[str] = None, **kwargs) -> list[Ad]:
        """Build an :class:`AdQuery` inline and return a materialized list."""
        return list(self.search_ads(AdQuery(keyword=keyword, **kwargs)))

    def find_ads_by_advertiser_name(
        self, name: str, *, max_advertisers: int = 1, **query_kwargs
    ) -> list[Ad]:
        """Resolve a name to advertiser id(s), then fetch their ads.

        Works on any source that supports both advertiser and page search —
        useful for backends (like the Meta scraper) that cannot keyword-search
        ad text but can look an advertiser up by name.
        """
        self._require("advertiser_search")
        self._require("page_search")
        advertisers = self.search_advertisers(name)[:max_advertisers]
        ids = [a.id for a in advertisers if a.id]
        if not ids:
            return []
        return list(self.search_ads(AdQuery(advertiser_ids=ids, **query_kwargs)))

    # -- helpers for subclasses ---------------------------------------- #
    def _require(self, capability: str) -> None:
        if not getattr(self.capabilities, capability, False):
            raise UnsupportedCapability(
                f"{self.__class__.__name__} does not support '{capability}' "
                f"(capabilities: {self.capabilities})"
            )

    def _validate_query(self, query: AdQuery) -> None:
        """Common pre-flight checks driven by declared capabilities."""
        caps = self.capabilities
        if query.keyword and not query.advertiser_ids and not caps.keyword_search:
            raise UnsupportedCapability(
                f"{self.__class__.__name__} cannot keyword-search ad text; "
                f"resolve an advertiser first (search_advertisers / "
                f"find_ads_by_advertiser_name)."
            )
        if query.advertiser_ids and not caps.page_search:
            raise UnsupportedCapability(
                f"{self.__class__.__name__} cannot search by advertiser id."
            )
        if query.political and not caps.political_ads:
            raise UnsupportedCapability(
                f"{self.__class__.__name__} does not cover political ads."
            )
        if (
            caps.max_advertiser_ids is not None
            and len(query.advertiser_ids) > caps.max_advertiser_ids
        ):
            raise ValueError(
                f"{self.__class__.__name__} accepts at most "
                f"{caps.max_advertiser_ids} advertiser ids per query."
            )
        if not query.keyword and not query.advertiser_ids:
            raise ValueError("AdQuery needs a keyword and/or advertiser_ids.")

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} platform={self.platform.value}>"
