"""Tests for MetaGraphSource (official Graph API adapter).

Mirrors the README example: ``src.search(keyword="running shoes",
countries=["DE"])`` — search something, find something, verify the data lines up.
"""

import pytest

from AdsLibrary import AdQuery, MetaGraphSource, Platform, UnsupportedCapability
from tests.conftest import FakeResponse, FakeSession


def make_source(responses):
    # session= is forwarded to the underlying MetaAdLibraryGraphAPI client
    return MetaGraphSource(
        access_token="TOKEN", session=FakeSession(responses), retry_backoff=0
    )


def test_capabilities():
    caps = make_source([]).capabilities
    assert caps.keyword_search is True
    assert caps.page_search is True
    assert caps.advertiser_search is False
    assert caps.requires_auth is True
    assert caps.max_advertiser_ids == 10


def test_search_running_shoes_maps_fields(graph_commercial_ad):
    src = make_source([FakeResponse({"data": [graph_commercial_ad], "paging": {}})])

    ads = src.search(keyword="running shoes", countries=["DE"], limit=50)

    assert len(ads) == 1
    ad = ads[0]
    # identity + advertiser
    assert ad.platform is Platform.META
    assert ad.id == "1234567890"
    assert ad.url == graph_commercial_ad["ad_snapshot_url"]
    assert ad.advertiser.id == "111222333"
    assert ad.advertiser.name == "Acme Running DE"
    # creative
    assert ad.title == "Acme Running Shoes"
    assert "running shoes" in ad.body.lower()
    # contacts mined from the body
    assert ad.contacts.emails == ["hi@acme.example"]
    assert ad.contacts.websites == ["https://acme.example"]
    assert ad.contacts.phones == ["+49 30 1234567"]
    # delivery metadata
    assert ad.start_date == "2026-01-05"
    assert ad.publisher_platforms == ["FACEBOOK", "INSTAGRAM"]
    assert ad.languages == ["de"]
    # commercial ad -> no metrics
    assert ad.metrics is None


def test_search_translates_query_to_request(graph_commercial_ad):
    src = make_source([FakeResponse({"data": [graph_commercial_ad], "paging": {}})])
    src.search(keyword="running shoes", countries=["DE"], exact=True)

    sent = src.client.session.calls[0]["params"]
    assert sent["search_terms"] == "running shoes"
    assert sent["search_type"] == "KEYWORD_EXACT_PHRASE"
    assert sent["ad_reached_countries"] == '["DE"]'
    assert sent["ad_type"] == "ALL"


def test_political_flag_sets_ad_type_and_maps_metrics(graph_political_ad):
    src = make_source([FakeResponse({"data": [graph_political_ad], "paging": {}})])

    ads = src.search(keyword="climate", countries=["US"], political=True)

    assert src.client.session.calls[0]["params"]["ad_type"] == "POLITICAL_AND_ISSUE_ADS"
    ad = ads[0]
    assert ad.metrics is not None
    assert ad.metrics.spend == {"lower_bound": "100", "upper_bound": "199"}
    assert ad.metrics.currency == "USD"
    assert ad.stop_date == "2026-02-15"
    assert ad.active is False  # has a stop time


def test_search_by_advertiser_ids(graph_commercial_ad):
    src = make_source([FakeResponse({"data": [graph_commercial_ad], "paging": {}})])
    ads = list(src.search_ads(AdQuery(advertiser_ids=["111222333"])))
    assert len(ads) == 1
    sent = src.client.session.calls[0]["params"]
    assert sent["search_page_ids"] == '["111222333"]'


def test_advertiser_search_unsupported():
    src = make_source([])
    with pytest.raises(UnsupportedCapability):
        src.search_advertisers("Acme")


def test_empty_query_raises():
    src = make_source([])
    with pytest.raises(ValueError):
        list(src.search_ads(AdQuery()))
