"""Tests for SnapchatPoliticalAdsSource (adapter)."""

import pytest

from AdsLibrary import AdQuery, Platform, SnapchatPoliticalAdsSource, UnsupportedCapability
from AdsLibrary.snapchat_api import SnapchatPoliticalAdsClient
from tests.conftest import FakeSnapSession


def make_source(session=None):
    client = SnapchatPoliticalAdsClient(session=session or FakeSnapSession())
    return SnapchatPoliticalAdsSource(client=client, years=[2026])


def test_capabilities():
    caps = make_source().capabilities
    assert caps.keyword_search is True
    assert caps.metrics is True
    assert caps.contacts is True
    assert caps.commercial_ads is False    # political only
    assert caps.requires_auth is False


def test_search_keyword_maps_fields():
    ads = make_source().search(keyword="climate")
    assert len(ads) == 1
    ad = ads[0]
    assert ad.platform is Platform.SNAPCHAT
    assert ad.id == "AD2"
    assert ad.advertiser.name == "Green Future PAC"
    assert ad.metrics.spend == "120"
    assert ad.metrics.impressions == "5000"
    assert ad.start_date == "2026-05-02"          # date normalized
    assert ad.countries == ["united states"]
    assert ad.creatives[0].images == ["https://snap.example/asset2"]


def test_contacts_billing_address():
    ad = make_source().search(keyword="climate")[0]
    assert ad.contacts.addresses == ["9 Oak Ave"]


def test_browse_all_with_empty_query():
    ads = list(make_source().search_ads(AdQuery()))
    assert len(ads) == 2   # empty query browses the whole dump


def test_advertiser_id_search_unsupported():
    with pytest.raises(UnsupportedCapability):
        list(make_source().search_ads(AdQuery(advertiser_ids=["123"])))
