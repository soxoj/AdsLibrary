"""Tests for MetaScraperSource (internal-endpoint scraper adapter).

Mirrors the README example: ``src.find_ads_by_advertiser_name("Marine Le Pen")``
— resolve a name to a page, fetch its ads, verify the data lines up.
"""

import pytest

from AdsLibrary import AdQuery, MetaScraperSource, Platform
from tests.conftest import FakeScraperClient


def make_source(ads=None):
    return MetaScraperSource(client=FakeScraperClient(ads=ads))


def test_capabilities():
    caps = make_source().capabilities
    assert caps.keyword_search is True
    assert caps.page_search is True
    assert caps.advertiser_search is True
    assert caps.requires_auth is False


def test_search_advertisers_resolves_name():
    src = make_source()
    advs = src.search_advertisers("Marine Le Pen")
    assert len(advs) == 1
    assert advs[0].id == FakeScraperClient.PAGE_ID
    assert advs[0].platform is Platform.META


def test_find_ads_by_advertiser_name_end_to_end():
    src = make_source()
    ads = src.find_ads_by_advertiser_name("Marine Le Pen")

    # two ads from the fixture page, mapped to the normalized model
    assert len(ads) == 2
    first = ads[0]
    assert first.platform is Platform.META
    assert first.id == "42"
    assert first.url == "https://www.facebook.com/ads/library/?id=42"
    assert first.title == "Campaign headline"
    assert first.advertiser.id == FakeScraperClient.PAGE_ID

    # contacts carried through from the scraper payload
    assert first.contacts.emails == ["marca@noticaribepeninsular.com.mx"]
    assert first.contacts.phones == ["+525583686255"]
    assert first.contacts.websites == ["https://noticaribepeninsular.com.mx/"]

    # media URLs extracted from image/video dicts
    assert first.creatives[0].images == [
        "https://img.example/1.jpg",
        "https://img.example/1_small.jpg",
    ]
    assert ads[1].creatives[0].videos == [
        "https://vid.example/hd.mp4",
        "https://vid.example/preview.jpg",
    ]

    # the page id resolved from the name is what got queried
    assert src.client.get_ads_calls == [FakeScraperClient.PAGE_ID]


def test_aggregate_contacts_matches_readme_example():
    """All unique contacts across the page == the README sample output."""
    src = make_source()
    ads = src.find_ads_by_advertiser_name("Noticaribe")

    emails = {e for ad in ads for e in ad.contacts.emails}
    phones = {p for ad in ads for p in ad.contacts.phones}
    websites = {w for ad in ads for w in ad.contacts.websites}

    assert emails == {
        "marca@noticaribepeninsular.com.mx",
        "noticaribe2018@gmail.com",
    }
    assert phones == {"+525583686255", "+529984287875"}
    assert websites == {
        "https://noticaribepeninsular.com.mx/",
        "https://facebook.com/NoticaribeInfo",
    }


def test_advertiser_from_url():
    src = make_source()
    adv = src.advertiser_from_url("https://www.facebook.com/MarineLePen/")
    assert adv.id == "987654321"
    assert adv.platform is Platform.META


def test_keyword_search_works():
    src = make_source()
    ads = src.search(keyword="running shoes")
    assert len(ads) == 2
    assert src.client.keyword_calls == ["running shoes"]
    # advertiser is populated from the per-ad page fields
    assert ads[0].advertiser.id == "116812033038668"
    assert ads[0].advertiser.name == "Noticaribe"


def test_search_by_page_id_directly():
    src = make_source()
    ads = list(src.search_ads(AdQuery(advertiser_ids=[FakeScraperClient.PAGE_ID])))
    assert len(ads) == 2
    assert all(a.platform is Platform.META for a in ads)
