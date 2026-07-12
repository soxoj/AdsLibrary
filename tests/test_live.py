"""Live end-to-end tests — hit the real services to verify API health.

These run by DEFAULT (no opt-in flag) so a broken upstream surfaces immediately.
For a fast, offline-only run, deselect them:

    pytest -m "not live"

The scraper needs no auth. The Graph API test needs a token in
``META_ACCESS_TOKEN`` (env or .env) — see the README for how to obtain one;
without it the test is reported xfail (not a silent skip).
"""

import os

import pytest

from AdsLibrary import (
    Ad,
    AdQuery,
    GoogleAdsTransparencySource,
    LinkedInAdLibrarySource,
    MetaGraphSource,
    MetaScraperSource,
    Platform,
    SnapchatPoliticalAdsSource,
    TikTokSource,
    XAdsRepositorySource,
)

# Page from the README example (Mexico FB-audiences study) — reliably runs
# contact-bearing ads (email / phone / website).
STUDY_PAGE_ID = "116812033038668"

pytestmark = pytest.mark.live

HAS_TOKEN = bool(os.environ.get("META_ACCESS_TOKEN"))
HAS_TIKTOK = bool(
    os.environ.get("TIKTOK_CLIENT_KEY") and os.environ.get("TIKTOK_CLIENT_SECRET")
)
HAS_X = bool(os.environ.get("X_AUTH_TOKEN") and os.environ.get("X_CT0"))


def _assert_well_formed(ads, platform=Platform.META):
    assert isinstance(ads, list)
    for ad in ads:
        assert isinstance(ad, Ad)
        assert ad.platform is platform
        assert ad.id


def _assert_well_formed_no_id(ads, platform=Platform.META):
    """Like _assert_well_formed but for sources whose ads have no id (X)."""
    assert isinstance(ads, list)
    for ad in ads:
        assert isinstance(ad, Ad)
        assert ad.platform is platform


# --------------------------------------------------------------------------- #
# Scraper (no auth) — always runs                                             #
# --------------------------------------------------------------------------- #
def test_scraper_live_keyword_search():
    """Keyword search returns ads with the expected normalized shape."""
    src = MetaScraperSource()
    ads = src.search(keyword="insurance")
    assert ads, "expected at least one ad for a common keyword"
    _assert_well_formed(ads)


def test_scraper_live_advertiser_resolution_and_ads():
    """Resolve a well-known advertiser by name, then fetch its ads."""
    src = MetaScraperSource()
    advertisers = src.search_advertisers("Nike")
    assert advertisers and advertisers[0].id

    ads = src.search(advertiser_ids=[advertisers[0].id])
    assert ads, "Nike is expected to have ads in the library"
    _assert_well_formed(ads)
    assert all(a.advertiser.id == advertisers[0].id for a in ads)


def test_scraper_live_contacts_extracted():
    """Original test.py flow: page -> ads -> mined contacts (email/phone/site).

    Asserts the contact extraction actually pulls valid data out of real ads,
    not just that ads come back.
    """
    src = MetaScraperSource()
    ads = src.search(advertiser_ids=[STUDY_PAGE_ID])
    assert ads, "study page expected to have ads"

    emails = {e for a in ads for e in a.contacts.emails}
    phones = {p for a in ads for p in a.contacts.phones}
    websites = {w for a in ads for w in a.contacts.websites}

    assert emails, "expected at least one email mined from the page's ads"
    assert phones, "expected at least one phone mined from the page's ads"
    assert websites, "expected at least one website mined from the page's ads"

    # the mined data is actually well-formed
    assert all("@" in e for e in emails)
    assert all(w.startswith("http") for w in websites)


def test_scraper_live_url_to_page_id():
    """Resolve a public Facebook page URL to its internal id."""
    src = MetaScraperSource()
    advertiser = src.advertiser_from_url("https://www.facebook.com/nike/")
    assert advertiser is not None
    assert advertiser.id and advertiser.id.isdigit()


# --------------------------------------------------------------------------- #
# Google Ads Transparency (no auth) — always runs                             #
# --------------------------------------------------------------------------- #
def test_google_live_advertiser_search_and_ads():
    """Resolve an advertiser by name, then fetch its creatives."""
    src = GoogleAdsTransparencySource()
    advertisers = src.search_advertisers("Nike")
    assert advertisers and advertisers[0].id.startswith("AR")

    ads = src.search(advertiser_ids=[advertisers[0].id])
    assert ads, "expected creatives for the advertiser"
    _assert_well_formed(ads, platform=Platform.GOOGLE)
    assert all(a.id.startswith("CR") for a in ads)


# --------------------------------------------------------------------------- #
# LinkedIn Ad Library (no auth) — always runs                                 #
# --------------------------------------------------------------------------- #
def test_linkedin_live_keyword_search():
    """Free-text keyword search returns ads with the expected shape."""
    src = LinkedInAdLibrarySource()
    ads = src.search(keyword="software", limit=10)
    assert ads, "expected ads for a common keyword"
    _assert_well_formed(ads, platform=Platform.LINKEDIN)
    assert all(a.id.isdigit() for a in ads)


# --------------------------------------------------------------------------- #
# Snapchat Political Ads (no auth) — always runs                              #
# --------------------------------------------------------------------------- #
def test_snapchat_live_download_and_browse():
    """Download the current-year dump and browse the political ads."""
    src = SnapchatPoliticalAdsSource()
    ads = src.search(limit=5)  # empty query -> browse the dump
    assert ads, "expected political ads in the current-year dump"
    _assert_well_formed(ads, platform=Platform.SNAPCHAT)
    # the dump carries spend metrics
    assert any(a.metrics and a.metrics.spend for a in ads)


# --------------------------------------------------------------------------- #
# X / Twitter Ads Repository                                                  #
# --------------------------------------------------------------------------- #
def test_x_live_advertiser_search():
    """Advertiser resolution by @handle — open, no login needed."""
    src = XAdsRepositorySource()
    advertisers = src.search_advertisers("nike")
    assert advertisers, "expected to resolve a well-known handle"
    assert advertisers[0].id and advertisers[0].platform is Platform.X


def test_x_live_export_auth_chain():
    """The export auth chain works on a guest session: create (no bearer) then
    status (with bearer). We don't wait for the multi-minute export to finish."""
    src = XAdsRepositorySource()
    advertisers = src.search_advertisers("nike")
    assert advertisers
    export_id = src.client.create_export(advertisers[0].id, "DE", "2026-01-01", "2026-06-30")
    assert export_id
    status = src.client.export_status(export_id)
    assert status.get("export_status") in {"InProgress", "Finished"}


# --------------------------------------------------------------------------- #
# Official Graph API — runs when a token is configured                        #
# --------------------------------------------------------------------------- #
@pytest.mark.xfail(
    not HAS_TOKEN,
    reason="META_ACCESS_TOKEN not configured (see README to obtain one)",
    strict=False,
    run=False,
)
def test_graph_live_political_search():
    src = MetaGraphSource()  # reads META_ACCESS_TOKEN
    ads = src.search(keyword="climate", countries=["US"], political=True, limit=5)
    _assert_well_formed(ads)


# --------------------------------------------------------------------------- #
# TikTok Commercial Content API — runs when research credentials are set       #
# --------------------------------------------------------------------------- #
@pytest.mark.xfail(
    not HAS_TIKTOK,
    reason="TIKTOK_CLIENT_KEY/SECRET not configured (needs approved research client)",
    strict=False,
    run=False,
)
def test_tiktok_live_advertiser_search():
    """Advertiser query — verified working with real research credentials."""
    src = TikTokSource()  # reads TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET
    advertisers = src.search_advertisers("Nike")
    assert advertisers, "expected advertisers for a common brand"
    assert all(a.id and a.platform is Platform.TIKTOK for a in advertisers)


def test_tiktok_live_ad_query():
    """Ad query — live-verified. Note: TikTok's endpoint has intermittent 500
    outages (the client retries); during a multi-day outage this may go red,
    which is an honest upstream-down signal."""
    src = TikTokSource()
    ads = src.search(keyword="games", countries=["FR"], limit=5)
    _assert_well_formed(ads, platform=Platform.TIKTOK)
