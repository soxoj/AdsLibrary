"""Tests for the LinkedInAdLibraryClient."""

import pytest

from AdsLibrary.linkedin_api import LinkedInAdLibraryClient
from tests.conftest import FakeLinkedInSession


def make_client(session=None):
    return LinkedInAdLibraryClient(session=session or FakeLinkedInSession())


def test_search_parses_cards():
    session = FakeLinkedInSession()
    ads = make_client(session).search_ads(keyword="software")

    assert [a["ad_id"] for a in ads] == ["111", "222"]
    # advertiser/text are scoped to each card (last match before its detail link)
    assert ads[0]["advertiser"] == "Acme Corp"
    assert "software tooling" in ads[0]["text"]
    assert ads[1]["advertiser"] == "Beta LLC"
    assert ads[1]["text"] == "Ad two about clouds"
    assert ads[0]["detail_url"].endswith("/ad-library/detail/111")
    # keyword went on the query string
    assert session.calls[0]["params"] == {"keyword": "software"}


def test_search_requires_a_term():
    with pytest.raises(ValueError):
        make_client().search_ads()


def test_search_limit():
    ads = make_client().search_ads(keyword="x", limit=1)
    assert len(ads) == 1


def test_get_ad_detail_parses_payer_and_advertiser():
    detail = make_client().get_ad_detail("111")
    assert detail["advertiser"] == "Acme Corp"
    assert detail["paying_entity"] == "Acme Holdings Inc"   # "Paid for by " stripped
    assert detail["text"].startswith("Full ad one text")
