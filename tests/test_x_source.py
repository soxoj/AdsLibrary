"""Tests for XAdsRepositorySource (adapter)."""

import pytest

from AdsLibrary import AdQuery, Platform, UnsupportedCapability, XAdsRepositorySource
from AdsLibrary.x_api import XAdsRepositoryClient
from tests.conftest import FakeXSession


def make_source(session=None):
    client = XAdsRepositoryClient(session=session or FakeXSession())
    return XAdsRepositorySource(client=client)


def test_capabilities():
    caps = make_source().capabilities
    assert caps.advertiser_search is True
    assert caps.keyword_search is False
    assert caps.metrics is True          # Impressions + Reach
    assert caps.requires_auth is False   # guest session, no login


def test_search_advertisers():
    advs = make_source().search_advertisers("nike")
    assert advs[0].id == "415859364"
    assert advs[0].name == "Nike"
    assert advs[0].url == "https://x.com/Nike"
    assert advs[0].platform is Platform.X


def test_search_ads_maps_csv_columns():
    ads = list(make_source().search_ads(
        AdQuery(advertiser_ids=["nike"], countries=["DE"],
                date_min="2026-05-01", date_max="2026-05-10")
    ))
    assert len(ads) == 1
    ad = ads[0]
    assert ad.platform is Platform.X
    assert ad.advertiser.name == "Nike"
    assert ad.body.startswith("Just do it")
    assert ad.metrics.impressions == "12000"
    assert ad.metrics.reach == 8000
    assert ad.start_date == "2026-05-01"
    assert ad.stop_date == "2026-05-10"


def test_bare_keyword_search_unsupported():
    with pytest.raises(UnsupportedCapability):
        list(make_source().search_ads(AdQuery(keyword="shoes")))
