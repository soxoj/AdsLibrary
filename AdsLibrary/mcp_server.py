"""MCP server exposing the AdsLibrary ad-source collection as tools.

Runs over stdio — the transport Claude Desktop / Claude Code use::

    python -m AdsLibrary.mcp_server      # from the repo root
    ads-library-mcp                      # if installed (pip install ".[mcp]")

No-auth sources (Meta scraper, Google, LinkedIn, Snapchat, X) work out of the
box. Token sources read their credentials from the environment:

    META_ACCESS_TOKEN                    -> meta_graph
    TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET -> tiktok
"""

from __future__ import annotations

from dataclasses import asdict
from itertools import islice
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from AdsLibrary import (
    AdQuery,
    Contacts,
    GoogleAdsTransparencySource,
    LinkedInAdLibrarySource,
    MetaGraphSource,
    MetaScraperSource,
    SnapchatPoliticalAdsSource,
    TikTokSource,
    UnsupportedCapability,
    XAdsRepositorySource,
)

mcp = FastMCP("ads-library")

# source key -> descriptor. `auth` lists the env vars a source needs (empty = none).
SOURCES: dict[str, dict[str, Any]] = {
    "meta_scraper": {
        "class": MetaScraperSource,
        "platform": "meta",
        "auth": [],
        "blurb": "No-auth Facebook/Meta Ad Library scraper. keyword · page · "
                 "advertiser-name search; mines emails/phones/websites.",
    },
    "meta_graph": {
        "class": MetaGraphSource,
        "platform": "meta",
        "auth": ["META_ACCESS_TOKEN"],
        "blurb": "Official Meta Graph Ad Library API. keyword · page; metrics + "
                 "contacts; EU-wide / political scope.",
    },
    "tiktok": {
        "class": TikTokSource,
        "platform": "tiktok",
        "auth": ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"],
        "blurb": "TikTok Commercial Content API. keyword · advertiser; reach "
                 "metrics; no ad text/contacts.",
    },
    "google": {
        "class": GoogleAdsTransparencySource,
        "platform": "google",
        "auth": [],
        "blurb": "Google Ads Transparency Center. advertiser search only; no "
                 "contacts/metrics.",
    },
    "linkedin": {
        "class": LinkedInAdLibrarySource,
        "platform": "linkedin",
        "auth": [],
        "blurb": "LinkedIn Ad Library. free-text keyword search; no contacts/metrics.",
    },
    "snapchat": {
        "class": SnapchatPoliticalAdsSource,
        "platform": "snapchat",
        "auth": [],
        "blurb": "Snapchat Political Ads. keyword (metadata) search; spend + "
                 "impressions and billing address.",
    },
    "x": {
        "class": XAdsRepositorySource,
        "platform": "x",
        "auth": [],
        "blurb": "X/Twitter Ads Repository (EU/DSA). advertiser @handle; "
                 "impressions + reach; runs on a guest session.",
    },
}


def _get_source(name: str):
    """Instantiate a source by key. Auth sources read creds from the env."""
    if name not in SOURCES:
        raise ValueError(f"Unknown source '{name}'. Valid: {', '.join(SOURCES)}.")
    return SOURCES[name]["class"]()


def _error(**ctx) -> dict:
    return ctx


@mcp.tool()
def list_sources() -> list[dict]:
    """List every ad-library source: platform, auth needs, and live capabilities.

    Call this first to see which sources are usable (no-auth ones are always
    available; token sources show ``available: false`` until their env vars are
    set) and what each supports (keyword/page/advertiser search, metrics,
    contacts).
    """
    result = []
    for name, meta in SOURCES.items():
        entry = {
            "source": name,
            "platform": meta["platform"],
            "requires_auth": bool(meta["auth"]),
            "auth_env": meta["auth"],
            "description": meta["blurb"],
        }
        try:
            entry["capabilities"] = asdict(meta["class"]().capabilities)
            entry["available"] = True
        except Exception as exc:  # e.g. missing credentials
            entry["available"] = False
            entry["unavailable_reason"] = str(exc)
        result.append(entry)
    return result


@mcp.tool()
def search_ads(
    source: str,
    keyword: Optional[str] = None,
    advertiser_ids: Optional[list[str]] = None,
    countries: Optional[list[str]] = None,
    date_min: Optional[str] = None,
    date_max: Optional[str] = None,
    political: bool = False,
    limit: int = 20,
) -> dict:
    """Search a source's ad library and return normalized ads.

    ``source`` is a key from ``list_sources`` (e.g. "meta_scraper", "linkedin",
    "google"). Give ``keyword`` for text search or ``advertiser_ids`` for
    by-page/advertiser search — which a source accepts depends on its
    capabilities (a mismatch returns a clear ``error``). Dates are "YYYY-MM-DD".
    """
    try:
        src = _get_source(source)
        query = AdQuery(
            keyword=keyword,
            advertiser_ids=advertiser_ids or [],
            countries=countries or ["ALL"],
            date_min=date_min,
            date_max=date_max,
            political=political,
            limit=limit,
        )
        ads = [ad.to_dict() for ad in islice(src.search_ads(query), limit)]
        return {"source": source, "count": len(ads), "ads": ads}
    except UnsupportedCapability as exc:
        return _error(source=source, error=f"unsupported for this source: {exc}")
    except Exception as exc:
        return _error(source=source, error=f"{type(exc).__name__}: {exc}")


@mcp.tool()
def search_advertisers(source: str, name: str, limit: int = 10) -> dict:
    """Resolve advertisers/pages by name for sources that support it
    (e.g. "meta_scraper", "tiktok", "google", "x")."""
    try:
        src = _get_source(source)
        advertisers = src.search_advertisers(name)[:limit]
        return {
            "source": source,
            "count": len(advertisers),
            "advertisers": [
                {"id": a.id, "name": a.name, "url": a.url, "verified": a.verified}
                for a in advertisers
            ],
        }
    except UnsupportedCapability as exc:
        return _error(source=source, error=f"unsupported for this source: {exc}")
    except Exception as exc:
        return _error(source=source, error=f"{type(exc).__name__}: {exc}")


@mcp.tool()
def facebook_page_contacts(name: str, limit: int = 30) -> dict:
    """Mine contact info from a Facebook/Meta page's ads — no auth required.

    Resolves the page by ``name`` to its internal Ad Library id, pulls its ads,
    and aggregates the unique emails, phone numbers and websites found in them.
    This is the project's original use case.
    """
    try:
        src = MetaScraperSource()
        advertisers = src.search_advertisers(name)
        if not advertisers:
            return _error(query=name, error=f"no Facebook page matched '{name}'")
        page_id = advertisers[0].id
        ads = list(islice(src.search_ads(AdQuery(advertiser_ids=[page_id])), limit))
        contacts = Contacts()
        for ad in ads:
            contacts = contacts.merge(ad.contacts)
        page_name = next(
            (ad.advertiser.name for ad in ads if ad.advertiser and ad.advertiser.name),
            advertisers[0].name,
        )
        return {
            "query": name,
            "page_id": page_id,
            "page_name": page_name,
            "ads_scanned": len(ads),
            "emails": contacts.emails,
            "phones": contacts.phones,
            "websites": contacts.websites,
        }
    except Exception as exc:
        return _error(query=name, error=f"{type(exc).__name__}: {exc}")


def main() -> None:
    """Console entry point — serve over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
