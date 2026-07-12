"""Tests for GoogleAdsTransparencySource (adapter)."""

import pytest

from AdsLibrary import AdQuery, GoogleAdsTransparencySource, Platform
from AdsLibrary import UnsupportedCapability
from AdsLibrary.google_api import GoogleAdsTransparencyClient
from tests.conftest import FakeGoogleSession


def make_source(session=None):
    client = GoogleAdsTransparencyClient(session=session or FakeGoogleSession())
    return GoogleAdsTransparencySource(client=client)


def test_capabilities():
    caps = make_source().capabilities
    assert caps.keyword_search is False       # no ad-text search
    assert caps.advertiser_search is True
    assert caps.page_search is True
    assert caps.contacts is False
    assert caps.requires_auth is False


def test_search_advertisers():
    advs = make_source().search_advertisers("Nike")
    assert advs[0].id == "AR13536189912721653761"
    assert advs[0].name == "Nike"
    assert advs[0].platform is Platform.GOOGLE


def test_find_ads_by_advertiser_name_end_to_end():
    ads = make_source().find_ads_by_advertiser_name("Nike", max_advertisers=1)
    assert len(ads) == 2
    ad = ads[0]
    assert ad.platform is Platform.GOOGLE
    assert ad.id == "CR17154964773184471041"
    assert ad.advertiser.id == "AR13536189912721653761"
    assert ad.start_date == "2026-03-18"
    assert ad.creatives[0].images == ["https://displayads.example/preview?creativeId=1"]
    assert ad.url.endswith("/creative/CR17154964773184471041")


def test_bare_keyword_search_unsupported():
    with pytest.raises(UnsupportedCapability):
        list(make_source().search_ads(AdQuery(keyword="running shoes")))


def test_search_by_advertiser_id_with_limit():
    ads = list(make_source().search_ads(AdQuery(advertiser_ids=["AR13536189912721653761"], limit=1)))
    assert len(ads) == 1
