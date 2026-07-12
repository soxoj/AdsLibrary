"""Tests for LinkedInAdLibrarySource (adapter)."""

import pytest

from AdsLibrary import AdQuery, LinkedInAdLibrarySource, Platform, UnsupportedCapability
from AdsLibrary.linkedin_api import LinkedInAdLibraryClient
from tests.conftest import FakeLinkedInSession


def make_source(session=None, enrich=False):
    client = LinkedInAdLibraryClient(session=session or FakeLinkedInSession())
    return LinkedInAdLibrarySource(client=client, enrich=enrich)


def test_capabilities():
    caps = make_source().capabilities
    assert caps.keyword_search is True
    assert caps.page_search is False
    assert caps.advertiser_search is False
    assert caps.requires_auth is False


def test_search_keyword_maps_to_ads():
    ads = make_source().search(keyword="software")
    assert len(ads) == 2
    ad = ads[0]
    assert ad.platform is Platform.LINKEDIN
    assert ad.id == "111"
    assert ad.advertiser.name == "Acme Corp"
    assert "software tooling" in ad.body
    assert ad.url.endswith("/ad-library/detail/111")


def test_enrich_fetches_detail_fields():
    ads = make_source(enrich=True).search(keyword="software", limit=1)
    ad = ads[0]
    # detail page text replaces the truncated search-card preview
    assert ad.body.startswith("Full ad one text")
    assert ad.raw["paying_entity"] == "Acme Holdings Inc"


def test_bare_advertiser_id_search_unsupported():
    with pytest.raises(UnsupportedCapability):
        list(make_source().search_ads(AdQuery(advertiser_ids=["123"])))
